"""Backend enseignant : création d'une séance, QR renouvelé, suivi des présences en direct, clôture, seuil d'absence."""
from datetime import date, datetime
from flask import Blueprint, request, jsonify, render_template, g, current_app
from models import db, Etudiant, Filiere, Seance, Presence, JustificatifAbsence
from justificatifs import jeton_formulaire
from security import enseignant_requis, emettre_jeton, fin_ts
import services

bp = Blueprint("enseignant", __name__)

def _json(): return request.get_json(silent=True) or {}
def _erreur(msg, code): return jsonify(ok=False, erreur=msg), code

def _effectif(seance):
    ids = [f.id for f in seance.filieres]
    return Etudiant.query.filter(Etudiant.filiere_id.in_(ids)).count() if ids else 0

def _seance(sid):
    """Séance appartenant à l'enseignant connecté, sinon None (une séance d'un autre enseignant est introuvable)."""
    s = db.session.get(Seance, sid)
    return s if s and s.enseignant_id == g.enseignant.id else None

def _resume(s):
    return dict(id=s.id, date=s.date.isoformat(), debut=s.heure_debut.strftime("%H:%M"), fin=s.heure_fin.strftime("%H:%M"),
                statut=s.statut, filieres=[f.code for f in s.filieres], total=_effectif(s))

@bp.get("/enseignant")
@enseignant_requis()
def page():
    fil = [dict(code=f.code, nom=f.nom, n=Etudiant.query.filter_by(filiere_id=f.id).count()) for f in Filiere.query.order_by(Filiere.nom)]
    demandes = (
        db.session.query(Presence.id, Etudiant.prenom, Etudiant.nom, Seance.date, Seance.heure_debut)
        .select_from(JustificatifAbsence)
        .join(Presence, JustificatifAbsence.presence_id == Presence.id)
        .join(Seance, Presence.seance_id == Seance.id)
        .join(Etudiant, Presence.etudiant_id == Etudiant.id)
        .filter(Seance.enseignant_id == g.enseignant.id, JustificatifAbsence.statut == "en_attente")
        .order_by(JustificatifAbsence.depose_le, Presence.id)
        .all()
    )
    return render_template(
        "teacher.html", prenom=g.enseignant.prenom, nom=g.enseignant.nom, filieres=fil,
        seuil=g.enseignant.max_heures_absence or 6, fin=fin_ts(g.session_active),
        demandes_justificatifs=demandes, justificatif_csrf=jeton_formulaire(),
    ), 200, {"Cache-Control": "no-store"}

# ---------- Séances ----------
@bp.post("/api/seances")
@enseignant_requis(api=True)
def creer_seance():
    services.cloturer_expirees()   # une séance oubliée la veille ne doit pas bloquer la création
    d = _json()
    codes = d.get("filieres")
    if not isinstance(codes, list) or not 1 <= len(set(map(str, codes))) <= 2: return _erreur("Choisissez une ou deux filières.", 422)
    filieres = Filiere.query.filter(Filiere.code.in_([str(c) for c in set(codes)])).all()
    if len(filieres) != len(set(map(str, codes))): return _erreur("Filière inconnue.", 422)
    try:
        jour = date.fromisoformat(str(d.get("date")))
        debut = datetime.strptime(str(d.get("debut")), "%H:%M").time(); fin = datetime.strptime(str(d.get("fin")), "%H:%M").time()
    except ValueError: return _erreur("Date ou heures invalides.", 422)
    if fin <= debut: return _erreur("L'heure de fin doit suivre l'heure de début.", 422)
    if current_app.config.get("AUTO_CLOTURE") and datetime.combine(jour, fin) < datetime.now():
        return _erreur("Cette séance est déjà terminée (heure de fin dépassée).", 422)
    if Seance.query.filter_by(enseignant_id=g.enseignant.id, statut="en_cours").first():
        return _erreur("Une séance est déjà en cours. Terminez-la avant d'en lancer une autre.", 409)
    s = Seance(enseignant_id=g.enseignant.id, date=jour, heure_debut=debut, heure_fin=fin, filieres=filieres)
    db.session.add(s); db.session.commit()
    return jsonify(ok=True, seance=_resume(s)), 201

@bp.get("/api/seances/en-cours")
@enseignant_requis(api=True)
def en_cours():
    services.cloturer_expirees()   # EF-10 : les absents sont calculés dès que l'heure de fin est passée
    s = Seance.query.filter_by(enseignant_id=g.enseignant.id, statut="en_cours").order_by(Seance.id.desc()).first()
    return jsonify(ok=True, seance=_resume(s) if s else None)

@bp.get("/api/seances/<int:sid>/qr")
@enseignant_requis(api=True)
def qr(sid):
    s = _seance(sid)
    if not s: return _erreur("Séance introuvable.", 404)
    if s.statut == "en_cours" and current_app.config.get("AUTO_CLOTURE") and services.fin_passee(s): services.cloturer(s)
    if s.statut != "en_cours": return _erreur("Séance terminée.", 409)
    return jsonify(ok=True, jeton=emettre_jeton(s.id))

@bp.get("/api/seances/<int:sid>/presences")
@enseignant_requis(api=True)
def presences(sid):
    s = _seance(sid)
    if not s: return _erreur("Séance introuvable.", 404)
    base = db.session.query(Presence, Etudiant).join(Etudiant, Presence.etudiant_id == Etudiant.id).filter(Presence.seance_id == s.id, Presence.statut == "present")
    derniers = base.order_by(Presence.horodatage.desc()).limit(6).all()
    return jsonify(ok=True, presents=base.count(), total=_effectif(s), statut=s.statut,
                   derniers=[dict(nom=f"{e.prenom} {e.nom}", heure=p.horodatage.isoformat() + "Z") for p, e in derniers])

@bp.post("/api/seances/<int:sid>/terminer")
@enseignant_requis(api=True)
def terminer(sid):
    """Clôture : tout étudiant des filières concernées sans présence est enregistré absent. Retourne les absents,
    ceux qui atteignent le seuil d'heures d'absence de l'enseignant, et si l'email d'avertissement (US06) est parti."""
    s = _seance(sid)
    if not s: return _erreur("Séance introuvable.", 404)
    absents = services.cloturer(s)
    if absents is None: return _erreur("Séance déjà terminée.", 409)
    return jsonify(ok=True, absents=absents)

# ---------- Seuil d'absence ----------
@bp.post("/api/seuil")
@enseignant_requis(api=True)
def seuil():
    h = _json().get("heures")
    if not isinstance(h, int) or isinstance(h, bool) or not 1 <= h <= 200: return _erreur("Seuil invalide (entier entre 1 et 200).", 422)
    g.enseignant.max_heures_absence = h; db.session.commit()
    return jsonify(ok=True, heures=h)


@bp.get("/api/enseignant/absences")
@enseignant_requis(api=True)
def historique_absences():
    filieres = Filiere.query.order_by(Filiere.code).all()
    code = request.args.get("filiere", "").strip()
    if not code and filieres:
        code = filieres[0].code
    filiere = next((f for f in filieres if f.code == code), None)
    if code and filiere is None:
        return _erreur("Filière introuvable.", 404)
    try:
        numero_page = max(1, int(request.args.get("page", 1)))
    except ValueError:
        return _erreur("Page invalide.", 422)

    seances, lignes = [], []
    if filiere:
        seances = Seance.query.filter(
            Seance.enseignant_id == g.enseignant.id,
            Seance.statut == "terminee",
            Seance.filieres.any(Filiere.id == filiere.id)
        ).all()
        if seances:
            lignes = (
                db.session.query(Presence, Etudiant, Seance)
                .join(Etudiant, Presence.etudiant_id == Etudiant.id)
                .join(Seance, Presence.seance_id == Seance.id)
                .filter(
                    Seance.enseignant_id == g.enseignant.id,
                    Seance.id.in_([s.id for s in seances]),
                    Etudiant.filiere_id == filiere.id
                )
                .order_by(Seance.date.desc(), Seance.heure_debut.desc(),
                          Etudiant.nom, Etudiant.prenom)
                .all()
            )
    absences = [r for r in lignes if r[0].statut == "absent"]
    presents = sum(1 for p, _, _ in lignes if p.statut == "present")
    total = len(absences)
    limite = 25
    pages = max(1, (total + limite - 1) // limite)
    numero_page = min(numero_page, pages)
    debut = (numero_page - 1) * limite
    return jsonify(
        ok=True,
        filieres=[dict(code=f.code, nom=f.nom) for f in filieres],
        filiere=code,
        statistiques=dict(
            seances=len(seances), presences=presents, absences=total,
            heures_absence=round(sum(services.heures_seance(s) for _, _, s in absences), 2),
            taux_absence=round(total * 100 / len(lignes), 1) if lignes else None
        ),
        historique=[dict(
            date=s.date.strftime("%d/%m/%Y"),
            horaire=f"{s.heure_debut:%H:%M} - {s.heure_fin:%H:%M}",
            etudiant=f"{e.prenom} {e.nom}", matricule=e.matricule,
            heures=round(services.heures_seance(s), 2)
        ) for _, e, s in absences[debut:debut + limite]],
        page=numero_page, pages=pages, total=total
    )
