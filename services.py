"""Logique métier partagée : clôture de séance (EF-10), heures d'absence, alerte de seuil (US06, US10)."""
from datetime import datetime
from flask import current_app
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from models import db, Enseignant, Etudiant, Filiere, Seance, Presence
import mailer

SEUIL_DEFAUT = 6   # heures, si l'enseignant n'a rien choisi


def filieres_avec_effectifs():
    effectifs = (db.session.query(Etudiant.filiere_id, func.count(Etudiant.id).label("effectif"))
                 .group_by(Etudiant.filiere_id).subquery())
    return (db.session.query(Filiere, func.coalesce(effectifs.c.effectif, 0))
            .outerjoin(effectifs, effectifs.c.filiere_id == Filiere.id))


def heures_seance(s):
    return (datetime.combine(s.date, s.heure_fin) - datetime.combine(s.date, s.heure_debut)).seconds / 3600


def debut_atteint(s):
    """La date et l'heure de début sont atteintes (heure locale du serveur)."""
    return datetime.combine(s.date, s.heure_debut) <= datetime.now()


def fin_passee(s):
    """La date et l'heure de fin sont atteintes (heure locale du serveur)."""
    return datetime.combine(s.date, s.heure_fin) <= datetime.now()


def heures_absence(etudiant_id, enseignant_id):
    """Total d'heures d'absence d'un étudiant dans les séances d'un enseignant."""
    q = (Seance.query.join(Presence, Presence.seance_id == Seance.id)
         .filter(Seance.enseignant_id == enseignant_id, Presence.etudiant_id == etudiant_id, Presence.statut == "absent"))
    return sum(heures_seance(s) for s in q)


def cloturer(s):
    """Clôture atomique, y compris les avertissements ; annule en cas d'échec."""
    try:
        return _cloturer(s)
    except IntegrityError:
        db.session.rollback()
        return None
    except Exception:
        db.session.rollback()
        raise


def _cloturer(s):
    """EF-10 : clôture la séance, marque absent tout étudiant des filières concernées sans présence,
    et prévient par email (US06) ceux qui franchissent le seuil de l'enseignant.
    Retourne la liste des absents, ou None si la séance était déjà clôturée (ou clôturée en même temps par une autre requête)."""
    if s.statut == "terminee":
        return None
    ids = [f.id for f in s.filieres]
    deja = {p.etudiant_id for p in Presence.query.filter_by(seance_id=s.id)}
    absents = [e for e in Etudiant.query.filter(Etudiant.filiere_id.in_(ids)).order_by(Etudiant.nom) if e.id not in deja] if ids else []
    db.session.add_all([Presence(etudiant_id=e.id, seance_id=s.id, statut="absent") for e in absents])
    s.statut = "terminee"
    ens = db.session.get(Enseignant, s.enseignant_id)
    seuil = ens.max_heures_absence or SEUIL_DEFAUT
    h_seance = heures_seance(s)
    sortie = []
    for e in absents:
        h = heures_absence(e.id, ens.id)
        franchi = (h - h_seance) < seuil <= h   # l'email part une seule fois : à la séance qui fait atteindre le seuil
        if franchi:
            mailer.preparer_avertissement(e, ens, h, seuil, s.id)
        sortie.append(dict(id=e.id, nom=f"{e.prenom} {e.nom}", matricule=e.matricule, heures_absence=round(h, 1),
                           seuil_atteint=h >= seuil, email_envoye=False, email_statut="en_attente" if franchi else None))
    db.session.commit()  # absences ET avertissements persistés ensemble
    return sortie


def cloturer_expirees():
    """Clôture toutes les séances en cours dont l'heure de fin est passée. Retourne leur nombre."""
    if not current_app.config.get("AUTO_CLOTURE"):
        return 0
    n = 0
    for s in Seance.query.filter_by(statut="en_cours").all():
        if fin_passee(s) and cloturer(s) is not None:
            n += 1
    return n
