"""Backend étudiant : inscription, connexion (session 2 h), vérification du visage, présence."""
import re, time
from flask import Blueprint, request, jsonify, render_template, redirect, session, g, abort, current_app
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash, check_password_hash
from models import db, Etudiant, Enseignant, Administrateur, Filiere, Seance, Presence, maintenant
from security import (fernet, emettre_jeton, lire_jeton, ouvrir_session, session_courante,
                      fermer_session, fin_ts, etudiant_requis)
import face, services, liveness

bp = Blueprint("etudiant", __name__)
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$"); MATRICULE = re.compile(r"^[A-Za-z0-9\-]{4,30}$")
ECHECS = {}   # email -> horodatages des échecs (en mémoire ; utiliser Redis si plusieurs processus)
ROLES = {"etudiant": (Etudiant, "/etudiant"), "enseignant": (Enseignant, "/enseignant"), "administrateur": (Administrateur, "/admin")}

def _json(): return request.get_json(silent=True) or {}
def _bloque(email):
    ECHECS[email] = [t for t in ECHECS.get(email, []) if t > time.time() - 900]
    return len(ECHECS[email]) >= 5

# ---------- EF-01 / EF-02 : inscription ----------
@bp.post("/api/etudiants/inscription")
def inscription():
    d = _json(); g_ = lambda k: str(d.get(k) or "").strip()
    prenom, nom, matricule, email, mdp = g_("prenom"), g_("nom"), g_("matricule"), g_("email").lower(), str(d.get("password") or "")
    fil = Filiere.query.filter((Filiere.code == g_("filiere")) | (Filiere.nom == g_("filiere"))).first()
    frames, err = d.get("visage"), []
    if not prenom or not nom: err.append("Nom et prénom obligatoires.")
    if not MATRICULE.match(matricule): err.append("Matricule invalide (4 à 30 caractères : lettres, chiffres, tiret).")
    if not EMAIL.match(email): err.append("Email invalide.")
    if len(mdp) < 8: err.append("Mot de passe : 8 caractères minimum.")
    if not fil: err.append("Filière inconnue.")
    if d.get("consentement") is not True: err.append("Le consentement pour l'enregistrement du visage est requis.")
    if not isinstance(frames, list) or not 3 <= len(frames) <= 8 or not all(isinstance(x, str) and len(x) < 300_000 for x in frames):
        err.append("Enregistrement du visage manquant ou invalide.")
    if err: return jsonify(ok=False, erreur=" ".join(err)), 422
    if Etudiant.query.filter((Etudiant.email == email) | (Etudiant.matricule == matricule)).first():
        return jsonify(ok=False, erreur="Un compte existe déjà avec cet email ou ce matricule."), 409
    gabarit, e = face.enroller(frames)
    if e: return jsonify(ok=False, erreur=e), 422
    db.session.add(Etudiant(prenom=prenom, nom=nom, email=email, matricule=matricule, filiere=fil,
                            mot_de_passe_hash=generate_password_hash(mdp),
                            donnees_faciales=fernet().encrypt(gabarit), consentement_visage_le=maintenant()))
    try: db.session.commit()
    except IntegrityError: db.session.rollback(); return jsonify(ok=False, erreur="Un compte existe déjà avec cet email ou ce matricule."), 409
    return jsonify(ok=True), 201

# ---------- Connexion / déconnexion (EF-07, RG-04) ----------
@bp.route("/connexion", methods=["GET", "POST"])
def connexion():
    if request.method == "GET": return render_template("login.html")
    f = request.form; role = f.get("role", "etudiant"); email = (f.get("email") or "").strip().lower()
    if _bloque(email): return render_template("login.html", erreur="Trop de tentatives. Réessayez dans 15 minutes."), 429
    cls, destination = ROLES.get(role, ROLES["etudiant"])
    u = cls.query.filter_by(email=email).first()
    if not u or not check_password_hash(u.mot_de_passe_hash, f.get("password", "")):
        ECHECS.setdefault(email, []).append(time.time())
        return render_template("login.html", erreur="Email ou mot de passe incorrect."), 401
    cur = session_courante()
    if cur and cur.utilisateur_id != u.id:   # pas de changement de profil pendant la session
        return render_template("login.html", erreur="Une session est déjà ouverte avec un autre profil. Déconnectez-vous d'abord."), 409
    ouvrir_session(u)
    return redirect(destination)

@bp.route("/deconnexion")
def deconnexion(): fermer_session(); return redirect("/connexion")

@bp.get("/etudiant")
@etudiant_requis()
def espace():
    return render_template("student.html", prenom=g.etudiant.prenom, fin=fin_ts(g.session_active), a_visage=bool(g.etudiant.donnees_faciales))

@bp.get("/api/etudiant/moi")
@etudiant_requis(api=True)
def moi():
    u = g.etudiant
    return jsonify(ok=True, nom=u.nom, prenom=u.prenom, matricule=u.matricule, filiere=u.filiere.nom, expire_ts=fin_ts(g.session_active), visage_enregistre=bool(u.donnees_faciales))

# ---------- EF-08 / RG-05 : reconnaissance faciale ----------
@bp.post("/api/visage/defi")
@etudiant_requis(api=True)
def defi_visage():
    session.pop("visage_ok", None)
    session.pop("visage_defi", None)
    return jsonify(ok=True, **liveness.nouveau_defi(g.session_active.id)), 201


@bp.post("/api/visage/verification")
@etudiant_requis(api=True)
def verification():
    session.pop("visage_ok", None)
    session.pop("visage_defi", None)
    liveness.revoquer(g.session_active.id)
    d = _json()
    if not isinstance(d, dict):
        return jsonify(ok=False, erreur="Objet JSON attendu."), 422
    frames = d.get("images")
    if not isinstance(frames, list) or not 3 <= len(frames) <= 8 or not all(isinstance(x, str) and len(x) < 300_000 for x in frames):
        return jsonify(ok=False, erreur="Images invalides."), 422
    if not g.etudiant.donnees_faciales: return jsonify(ok=False, erreur="Aucun visage enregistré pour ce compte. Contactez l'administrateur."), 403   # compte créé par l'admin
    if not liveness.bypass_test():
        actions = liveness.consommer_defi(d.get("defi"), g.session_active.id)
        if actions is None:
            return jsonify(ok=False, erreur="Défi absent, expiré ou déjà utilisé. Recommencez la vérification."), 403
        if len(frames) != 6:
            return jsonify(ok=False, erreur="Six captures sont nécessaires : deux par position."), 422
        try:
            vivant, erreur = liveness.verifier(frames, actions)
        except liveness.ServiceIndisponible as e:
            return jsonify(ok=False, erreur=str(e)), 503
        except ValueError as e:
            return jsonify(ok=False, erreur=str(e)), 422
        if not vivant:
            return jsonify(ok=False, erreur=erreur), 403
    ok, e = face.verifier(frames, fernet().decrypt(g.etudiant.donnees_faciales))
    if not ok: session.pop("visage_ok", None); return jsonify(ok=False, erreur=e), 403
    if not liveness.bypass_test():
        if not liveness.accorder(d["defi"], g.session_active.id):
            return jsonify(ok=False, erreur="Un nouveau défi a été demandé. Recommencez la vérification."), 403
        session["visage_defi"] = d["defi"]
    session["visage_ok"] = time.time() + current_app.config["FACE_VALID_SECONDS"]
    return jsonify(ok=True)

@bp.post("/api/visage/enregistrement")
@etudiant_requis(api=True)
def enregistrement_visage():
    """EF-02 : enregistre le visage d'un étudiant connecté qui n'en a pas encore (compte créé par l'administrateur, ou visage réinitialisé)."""
    d = _json(); frames = d.get("images")
    if d.get("consentement") is not True: return jsonify(ok=False, erreur="Le consentement pour l'enregistrement du visage est requis."), 422
    if not isinstance(frames, list) or not 3 <= len(frames) <= 8 or not all(isinstance(x, str) and len(x) < 300_000 for x in frames):
        return jsonify(ok=False, erreur="Images invalides."), 422
    if g.etudiant.donnees_faciales:
        return jsonify(ok=False, erreur="Un visage est déjà enregistré. Demandez à l'administrateur de le réinitialiser."), 409
    gabarit, e = face.enroller(frames)
    if e: return jsonify(ok=False, erreur=e), 422
    g.etudiant.donnees_faciales = fernet().encrypt(gabarit); g.etudiant.consentement_visage_le = maintenant()
    db.session.commit()
    return jsonify(ok=True), 201

# ---------- EF-09 : scan du QR et présence (RG-01, 02, 03, 05) ----------
@bp.post("/api/presence")
@etudiant_requis(api=True)
def presence():
    valide = (session.get("visage_ok", 0) >= time.time()) if liveness.bypass_test() else liveness.autorise(session.get("visage_defi"), g.session_active.id)
    if not valide:
        return jsonify(ok=False, code="visage_requis", erreur="Vérifiez d'abord votre visage."), 403
    sid = lire_jeton(str(_json().get("jeton_qr") or ""))
    if sid is None: return jsonify(ok=False, erreur="QR invalide ou expiré. Scannez le QR actuellement affiché."), 400
    s = db.session.get(Seance, sid)
    if s and s.statut == "en_cours" and current_app.config.get("AUTO_CLOTURE") and services.fin_passee(s): services.cloturer(s)   # EF-10 : heure de fin dépassée
    if not s or s.statut != "en_cours": return jsonify(ok=False, erreur="Cette séance n'est pas ouverte."), 400
    if g.etudiant.filiere_id not in {f.id for f in s.filieres}:
        return jsonify(ok=False, erreur="Cette séance ne concerne pas votre filière."), 403
    if current_app.config.get("AUTO_CLOTURE") and not services.debut_atteint(s):
        return jsonify(ok=False, code="seance_non_commencee",
                       erreur="Cette séance n'a pas encore commencé."), 409
    if not liveness.bypass_test() and not liveness.consommer_autorisation(session.get("visage_defi"), g.session_active.id):
        db.session.rollback()
        return jsonify(ok=False, code="visage_requis", erreur="Vérifiez d'abord votre visage."), 403
    p = Presence(etudiant_id=g.etudiant.id, seance_id=s.id)
    db.session.add(p)
    try: db.session.commit()
    except IntegrityError: db.session.rollback(); return jsonify(ok=False, erreur="Votre présence est déjà enregistrée pour cette séance."), 409
    session.pop("visage_ok", None)   # nouveau contrôle du visage pour tout autre scan
    session.pop("visage_defi", None)
    return jsonify(ok=True, horodatage=p.horodatage.isoformat() + "Z"), 201

@bp.get("/api/dev/qr/<int:sid>")   # DEV uniquement ; en production l'enseignant utilise /api/seances/<id>/qr
def dev_qr(sid):
    if not (current_app.debug or current_app.testing): abort(404)
    return jsonify(jeton=emettre_jeton(sid))
