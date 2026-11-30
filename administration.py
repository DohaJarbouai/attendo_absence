"""Backend administrateur : création / suppression des comptes (enseignants, étudiants, administrateurs) et des filières."""
import csv, io, re, secrets
from collections import defaultdict
from datetime import date, datetime, timedelta
from flask import Blueprint, request, jsonify, render_template, g, Response
from sqlalchemy import func, or_
from sqlalchemy.orm import aliased
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash
from models import (db, Utilisateur, Etudiant, Enseignant, Administrateur, Filiere,
                    Seance, Presence, SessionActive, seance_filiere)
from security import admin_requis
import services

bp = Blueprint("administration", __name__)
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MATRICULE = re.compile(r"^[A-Za-z0-9\-]{4,30}$")
CODE = re.compile(r"^[A-Za-z0-9\-]{2,10}$")
ROLES = {"etudiant": Etudiant, "enseignant": Enseignant, "administrateur": Administrateur}

def _json(): return request.get_json(silent=True) or {}
def _txt(d, k): return str(d.get(k) or "").strip()
def _erreur(msg, code): return jsonify(ok=False, erreur=msg), code

def _utilisateur(u, codes):
    return dict(id=u.id, nom=u.nom, prenom=u.prenom, email=u.email, role=u.role,
                matricule=getattr(u, "matricule", None), filiere_id=getattr(u, "filiere_id", None),
                filiere=codes.get(getattr(u, "filiere_id", None)), visage=(bool(u.donnees_faciales) if u.role == "etudiant" else None), cree_le=u.cree_le.isoformat() + "Z" if u.cree_le else None)

@bp.get("/admin")
@admin_requis()
def page(): return render_template("admin.html")

# ---------- Comptes utilisateurs ----------
@bp.get("/api/admin/utilisateurs")
@admin_requis(api=True)
def liste_utilisateurs():
    role = request.args.get("role")
    if role and role not in ROLES:
        return _erreur("Rôle invalide.", 422)
    u = Utilisateur.__table__.c
    comptes = (db.session.query(u.id, u.nom, u.prenom, u.email, u.role, u.matricule, u.filiere_id,
                                Filiere.code.label("filiere"), u.cree_le,
                                (func.length(u.donnees_faciales) > 0).label("visage"))
               .select_from(Utilisateur.__table__)
               .outerjoin(Filiere, Filiere.id == u.filiere_id))
    if role:
        comptes = comptes.filter(u.role == role)
    resultat = []
    for ligne in comptes.order_by(u.nom, u.prenom):
        compte = dict(ligne._mapping)
        compte["cree_le"] = ligne.cree_le.isoformat() + "Z" if ligne.cree_le else None
        if ligne.role == "etudiant":
            compte["visage"] = bool(ligne.visage)
        else:
            compte.update(matricule=None, filiere_id=None, filiere=None, visage=None)
        resultat.append(compte)
    return jsonify(ok=True, utilisateurs=resultat)

@bp.post("/api/admin/utilisateurs")
@admin_requis(api=True)
def creer_utilisateur():
    d = _json()
    role, prenom, nom, email = _txt(d, "role").lower(), _txt(d, "prenom"), _txt(d, "nom"), _txt(d, "email").lower()
    matricule, ref_fil, mdp = _txt(d, "matricule"), _txt(d, "filiere"), str(d.get("password") or "")
    err, fil = [], None
    if role not in ROLES: err.append("Rôle invalide.")
    if not prenom or not nom or len(prenom) > 60 or len(nom) > 60: err.append("Nom et prénom obligatoires (60 caractères maximum).")
    if not EMAIL.match(email) or len(email) > 120: err.append("Email invalide.")
    if mdp and len(mdp) < 8: err.append("Mot de passe : 8 caractères minimum.")
    if role == "etudiant":
        fil = Filiere.query.filter((Filiere.code == ref_fil) | (Filiere.nom == ref_fil)).first() if ref_fil else None
        if not fil: err.append("Une filière existante est obligatoire pour un étudiant.")
        if not MATRICULE.match(matricule): err.append("Matricule invalide (4 à 30 caractères : lettres, chiffres, tiret).")
    if err: return _erreur(" ".join(err), 422)
    if Utilisateur.query.filter_by(email=email).first(): return _erreur("Un compte existe déjà avec cet email.", 409)
    if role == "etudiant" and Etudiant.query.filter_by(matricule=matricule).first():
        return _erreur("Un étudiant existe déjà avec ce matricule.", 409)
    temporaire = None if mdp else secrets.token_urlsafe(9)   # mot de passe généré, montré une seule fois
    champs = dict(prenom=prenom, nom=nom, email=email, mot_de_passe_hash=generate_password_hash(mdp or temporaire))
    if role == "etudiant": champs.update(matricule=matricule, filiere=fil)   # visage à enregistrer plus tard par l'étudiant
    u = ROLES[role](**champs)
    db.session.add(u)
    try: db.session.commit()
    except IntegrityError: db.session.rollback(); return _erreur("Un compte existe déjà avec cet email ou ce matricule.", 409)
    return jsonify(ok=True, utilisateur=_utilisateur(u, {f.id: f.code for f in Filiere.query}), mot_de_passe_temporaire=temporaire), 201

@bp.delete("/api/admin/utilisateurs/<int:uid>")
@admin_requis(api=True)
def supprimer_utilisateur(uid):
    u = db.session.get(Utilisateur, uid)
    if not u: return _erreur("Compte introuvable.", 404)
    if u.id == g.admin.id: return _erreur("Vous ne pouvez pas supprimer votre propre compte.", 409)
    if u.role == "enseignant" and Seance.query.filter_by(enseignant_id=uid).first():
        return _erreur("Cet enseignant a des séances enregistrées : suppression impossible.", 409)
    if u.role == "etudiant" and Presence.query.filter_by(etudiant_id=uid).first():
        return _erreur("Cet étudiant a un historique de présence : suppression impossible.", 409)
    SessionActive.query.filter_by(utilisateur_id=uid).delete()
    db.session.delete(u); db.session.commit()
    return jsonify(ok=True)

# ---------- Filières ----------
@bp.get("/api/admin/filieres")
@admin_requis(api=True)
def liste_filieres():
    return jsonify(ok=True, filieres=[dict(id=f.id, code=f.code, nom=f.nom, etudiants=n)
                                      for f, n in services.filieres_avec_effectifs().order_by(Filiere.code)])

@bp.post("/api/admin/filieres")
@admin_requis(api=True)
def creer_filiere():
    d = _json(); code, nom = _txt(d, "code").upper(), _txt(d, "nom")
    err = []
    if not CODE.match(code): err.append("Code invalide (2 à 10 caractères : lettres, chiffres, tiret).")
    if not 2 <= len(nom) <= 80: err.append("Nom obligatoire (2 à 80 caractères).")
    if err: return _erreur(" ".join(err), 422)
    if Filiere.query.filter((Filiere.code == code) | (func.lower(Filiere.nom) == nom.lower())).first():
        return _erreur("Une filière existe déjà avec ce code ou ce nom.", 409)
    f = Filiere(code=code, nom=nom); db.session.add(f)
    try: db.session.commit()
    except IntegrityError: db.session.rollback(); return _erreur("Une filière existe déjà avec ce code ou ce nom.", 409)
    return jsonify(ok=True, filiere=dict(id=f.id, code=f.code, nom=f.nom, etudiants=0)), 201

@bp.delete("/api/admin/filieres/<int:fid>")
@admin_requis(api=True)
def supprimer_filiere(fid):
    f = db.session.get(Filiere, fid)
    if not f: return _erreur("Filière introuvable.", 404)
    if Etudiant.query.filter_by(filiere_id=fid).first(): return _erreur("Des étudiants sont inscrits dans cette filière : suppression impossible.", 409)
    if db.session.query(seance_filiere).filter_by(filiere_id=fid).first(): return _erreur("Des séances concernent cette filière : suppression impossible.", 409)
    db.session.delete(f); db.session.commit()
    return jsonify(ok=True)

# ---------- US13 : modifier un compte, réinitialiser le visage ----------
@bp.put("/api/admin/utilisateurs/<int:uid>")
@admin_requis(api=True)
def modifier_utilisateur(uid):
    """Champs facultatifs : prenom, nom, email, matricule et filiere (étudiant), password, generer_mot_de_passe. Le rôle ne change pas."""
    u = db.session.get(Utilisateur, uid)
    if not u: return _erreur("Compte introuvable.", 404)
    d = _json(); err = []
    prenom, nom, email = _txt(d, "prenom") or u.prenom, _txt(d, "nom") or u.nom, _txt(d, "email").lower() or u.email
    mdp = str(d.get("password") or "")
    if len(prenom) > 60 or len(nom) > 60: err.append("Nom et prénom : 60 caractères maximum.")
    if not EMAIL.match(email) or len(email) > 120: err.append("Email invalide.")
    if mdp and len(mdp) < 8: err.append("Mot de passe : 8 caractères minimum.")
    fil, matricule = None, None
    if u.role == "etudiant":
        ref = _txt(d, "filiere")
        if ref:
            fil = Filiere.query.filter((Filiere.code == ref) | (Filiere.nom == ref)).first()
            if not fil: err.append("Filière inconnue.")
        matricule = _txt(d, "matricule") or u.matricule
        if not MATRICULE.match(matricule or ""): err.append("Matricule invalide (4 à 30 caractères : lettres, chiffres, tiret).")
    if err: return _erreur(" ".join(err), 422)
    if email != u.email and Utilisateur.query.filter_by(email=email).first(): return _erreur("Un compte existe déjà avec cet email.", 409)
    if u.role == "etudiant" and matricule != u.matricule and Etudiant.query.filter_by(matricule=matricule).first():
        return _erreur("Un étudiant existe déjà avec ce matricule.", 409)
    temporaire = None
    if d.get("generer_mot_de_passe"): temporaire = secrets.token_urlsafe(9); mdp = temporaire
    u.prenom, u.nom, u.email = prenom, nom, email
    if u.role == "etudiant":
        u.matricule = matricule
        if fil: u.filiere = fil
    if mdp:
        u.mot_de_passe_hash = generate_password_hash(mdp)
        if u.id != g.admin.id: SessionActive.query.filter_by(utilisateur_id=u.id, active=True).update({"active": False})   # force une nouvelle connexion
    try: db.session.commit()
    except IntegrityError: db.session.rollback(); return _erreur("Un compte existe déjà avec cet email ou ce matricule.", 409)
    return jsonify(ok=True, utilisateur=_utilisateur(u, {f.id: f.code for f in Filiere.query}), mot_de_passe_temporaire=temporaire)

@bp.delete("/api/admin/utilisateurs/<int:uid>/visage")
@admin_requis(api=True)
def reinitialiser_visage(uid):
    """Efface le gabarit facial : l'étudiant devra enregistrer à nouveau son visage (échec de reconnaissance, nouvelle apparence...)."""
    u = db.session.get(Utilisateur, uid)
    if not u or u.role != "etudiant": return _erreur("Étudiant introuvable.", 404)
    u.donnees_faciales = None; u.consentement_visage_le = None; db.session.commit()
    return jsonify(ok=True)

# ---------- US14 : modifier une filière ----------
@bp.put("/api/admin/filieres/<int:fid>")
@admin_requis(api=True)
def modifier_filiere(fid):
    f = db.session.get(Filiere, fid)
    if not f: return _erreur("Filière introuvable.", 404)
    d = _json(); code, nom = _txt(d, "code").upper() or f.code, _txt(d, "nom") or f.nom
    err = []
    if not CODE.match(code): err.append("Code invalide (2 à 10 caractères : lettres, chiffres, tiret).")
    if not 2 <= len(nom) <= 80: err.append("Nom obligatoire (2 à 80 caractères).")
    if err: return _erreur(" ".join(err), 422)
    if Filiere.query.filter(Filiere.id != fid, (Filiere.code == code) | (func.lower(Filiere.nom) == nom.lower())).first():
        return _erreur("Une filière existe déjà avec ce code ou ce nom.", 409)
    f.code, f.nom = code, nom
    try: db.session.commit()
    except IntegrityError: db.session.rollback(); return _erreur("Une filière existe déjà avec ce code ou ce nom.", 409)
    return jsonify(ok=True, filiere=dict(id=f.id, code=f.code, nom=f.nom, etudiants=Etudiant.query.filter_by(filiere_id=f.id).count()))

# ---------- EF-11 / US15 : historique des absences (RG-06 : administrateur uniquement) ----------
def _historique_requete():
    """Filtres (query string) : q (nom, prénom, matricule), filiere (code), statut (absent|present), seance (id), du / au (AAAA-MM-JJ)."""
    a = request.args; Ens = aliased(Enseignant)
    q = (db.session.query(Presence, Etudiant, Seance, Ens, Filiere)
         .join(Etudiant, Presence.etudiant_id == Etudiant.id)
         .join(Seance, Presence.seance_id == Seance.id)
         .join(Ens, Seance.enseignant_id == Ens.id)
         .join(Filiere, Etudiant.filiere_id == Filiere.id))
    if a.get("statut") in ("present", "absent"): q = q.filter(Presence.statut == a["statut"])
    if a.get("filiere"): q = q.filter(Filiere.code == a["filiere"])
    if a.get("seance", "").isdigit(): q = q.filter(Seance.id == int(a["seance"]))
    t = (a.get("q") or "").strip()
    if t:
        like = f"%{t}%"
        q = q.filter(or_(Etudiant.nom.ilike(like), Etudiant.prenom.ilike(like), Etudiant.matricule.ilike(like),
                         (Etudiant.prenom + " " + Etudiant.nom).ilike(like)))
    try: q = q.filter(Seance.date >= date.fromisoformat(a.get("du", "")))
    except ValueError: pass
    try: q = q.filter(Seance.date <= date.fromisoformat(a.get("au", "")))
    except ValueError: pass
    return q.order_by(Seance.date.desc(), Seance.heure_debut.desc(), Etudiant.nom, Etudiant.prenom)

def _ligne(p, e, s, ens, f):
    return dict(date=s.date.strftime("%d/%m/%Y"), seance_id=s.id,
                seance=f"{s.heure_debut:%H:%M}–{s.heure_fin:%H:%M} · {ens.prenom} {ens.nom}",
                etudiant=f"{e.prenom} {e.nom}", matricule=e.matricule, filiere=f.code, statut=p.statut,
                horodatage=(p.horodatage.isoformat() + "Z") if p.statut == "present" and p.horodatage else None)

@bp.get("/api/admin/historique")
@admin_requis(api=True)
def historique():
    services.cloturer_expirees()
    try:
        page = max(1, int(request.args.get("page", 1))); limite = min(200, max(1, int(request.args.get("limit", 50))))
    except ValueError: return _erreur("Pagination invalide.", 422)
    q = _historique_requete()
    return jsonify(ok=True, total=q.count(), page=page, limite=limite,
                   lignes=[_ligne(*r) for r in q.offset((page - 1) * limite).limit(limite)])

def _cellule_csv(v):
    v = "" if v is None else str(v)
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v   # évite l'injection de formule dans Excel

@bp.get("/api/admin/historique.csv")
@admin_requis(api=True)
def historique_csv():
    services.cloturer_expirees()
    sortie = io.StringIO(); w = csv.writer(sortie, delimiter=";")
    w.writerow(["Date", "Séance", "Étudiant", "Matricule", "Filière", "Statut"])
    for r in _historique_requete():
        l = _ligne(*r)
        w.writerow([_cellule_csv(x) for x in (l["date"], l["seance"], l["etudiant"], l["matricule"], l["filiere"], "Absent" if l["statut"] == "absent" else "Présent")])
    return Response("\ufeff" + sortie.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=historique-absences.csv"})

# ---------- EF-11 / US16 : statistiques d'absence ----------
def _taux(absences, total): return round(100 * absences / total, 1) if total else 0.0

@bp.get("/api/admin/statistiques")
@admin_requis(api=True)
def statistiques():
    """Indicateurs, taux d'absence par filière et évolution hebdomadaire (8 dernières semaines). Seules les séances terminées comptent."""
    services.cloturer_expirees()
    aujourdhui = date.today(); debut_mois = aujourdhui.replace(day=1); mois_suivant = (debut_mois + timedelta(days=32)).replace(day=1)
    lignes = (db.session.query(Presence.statut, Presence.etudiant_id, Seance.enseignant_id, Seance.date, Seance.heure_debut, Seance.heure_fin, Filiere.code)
              .join(Seance, Presence.seance_id == Seance.id)
              .join(Etudiant, Presence.etudiant_id == Etudiant.id)
              .join(Filiere, Etudiant.filiere_id == Filiere.id)
              .filter(Seance.statut == "terminee").all())
    depuis = aujourdhui - timedelta(weeks=7); lundi0 = depuis - timedelta(days=depuis.weekday())
    total = absences = 0; par_fil = defaultdict(lambda: [0, 0]); par_sem = defaultdict(lambda: [0, 0]); heures = defaultdict(float)
    for statut, eid, tid, d, hd, hf, code in lignes:
        a = 1 if statut == "absent" else 0
        total += 1; absences += a
        par_fil[code][0] += a; par_fil[code][1] += 1
        lundi = d - timedelta(days=d.weekday())
        if lundi >= lundi0: par_sem[lundi][0] += a; par_sem[lundi][1] += 1
        if a: heures[(eid, tid)] += (datetime.combine(d, hf) - datetime.combine(d, hd)).seconds / 3600
    seuils = {e.id: e.max_heures_absence or services.SEUIL_DEFAUT for e in Enseignant.query}
    alertes = sum(1 for (eid, tid), h in heures.items() if h >= seuils.get(tid, services.SEUIL_DEFAUT))
    return jsonify(ok=True,
        kpis=dict(etudiants=Etudiant.query.count(),
                  seances_mois=Seance.query.filter(Seance.date >= debut_mois, Seance.date < mois_suivant).count(),
                  taux_absence_moyen=_taux(absences, total) if total else None, alertes_seuil=alertes),
        par_filiere=[dict(code=f.code, nom=f.nom, absences=par_fil[f.code][0], total=par_fil[f.code][1], taux=_taux(*par_fil[f.code]))
                     for f in Filiere.query.order_by(Filiere.code)],
        hebdo=[dict(semaine=l.isoformat(), taux=_taux(*par_sem[l])) for l in sorted(par_sem)])
