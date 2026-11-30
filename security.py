"""Sessions (2 h pour l'étudiant, 12 h pour l'enseignant et l'administrateur), chiffrement du gabarit facial, jetons QR signés, décorateur d'accès."""
import os, uuid, calendar
from datetime import timedelta
from functools import wraps
from cryptography.fernet import Fernet
from flask import current_app, session, jsonify, redirect, g
from itsdangerous import URLSafeTimedSerializer, BadSignature
from sqlalchemy.orm import joinedload
from models import db, SessionActive, maintenant

def fernet():
    k = current_app.config.get("FACE_KEY") or os.environ.get("FACE_KEY")
    if not k:   # DEV uniquement : clé générée dans .face_key. En production, définir FACE_KEY (hors dépôt Git).
        p = os.path.join(current_app.root_path, ".face_key")
        if not os.path.exists(p): open(p, "wb").write(Fernet.generate_key())
        k = open(p, "rb").read()
    return Fernet(k)

def _ser(): return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="qr-seance")
def emettre_jeton(seance_id): return _ser().dumps({"s": seance_id, "j": uuid.uuid4().hex[:8]})
def lire_jeton(t):
    c = current_app.config
    try: return _ser().loads(t, max_age=c["QR_VALIDITY"] + c["QR_TOLERANCE"])["s"]
    except (BadSignature, KeyError, TypeError): return None

def ouvrir_session(u):
    SessionActive.query.filter_by(utilisateur_id=u.id, active=True).update({"active": False})  # une seule session active
    s = SessionActive(utilisateur_id=u.id, jeton=uuid.uuid4().hex,
                      expire_le=maintenant() + timedelta(hours=current_app.config["SESSION_HOURS" if u.role == "etudiant" else "SESSION_HOURS_STAFF"]))
    db.session.add(s); db.session.commit()
    session.clear(); session["sid"] = s.jeton
    return s

def session_courante():
    sid = session.get("sid")
    s = (SessionActive.query.options(joinedload(SessionActive.utilisateur))
         .filter_by(jeton=sid, active=True).first()) if sid else None
    if s and s.expire_le > maintenant(): return s
    if s: s.active = False; db.session.commit()
    return None

def fermer_session():
    s = session_courante()
    if s: s.active = False; db.session.commit()
    session.clear()

def fin_ts(s): return calendar.timegm(s.expire_le.timetuple())

def etudiant_requis(api=False):
    def deco(f):
        @wraps(f)
        def w(*a, **k):
            s = session_courante()
            if not s or s.utilisateur.role != "etudiant":
                return (jsonify(ok=False, erreur="Session expirée. Reconnectez-vous."), 401) if api else redirect("/connexion")
            g.session_active, g.etudiant = s, s.utilisateur
            return f(*a, **k)
        return w
    return deco

def admin_requis(api=False):
    """Réserve une route à l'administrateur : 401 sans session, 403 si la session est celle d'un autre rôle."""
    def deco(f):
        @wraps(f)
        def w(*a, **k):
            s = session_courante()
            if not s or s.utilisateur.role != "administrateur":
                if api: return (jsonify(ok=False, erreur="Session expirée. Reconnectez-vous."), 401) if not s else (jsonify(ok=False, erreur="Accès réservé à l'administrateur."), 403)
                return redirect("/connexion")
            g.session_active, g.admin = s, s.utilisateur
            return f(*a, **k)
        return w
    return deco

def enseignant_requis(api=False):
    """Réserve une route à l'enseignant : 401 sans session, 403 si la session est celle d'un autre rôle."""
    def deco(f):
        @wraps(f)
        def w(*a, **k):
            s = session_courante()
            if not s or s.utilisateur.role != "enseignant":
                if api: return (jsonify(ok=False, erreur="Session expirée. Reconnectez-vous."), 401) if not s else (jsonify(ok=False, erreur="Accès réservé à l'enseignant."), 403)
                return redirect("/connexion")
            g.session_active, g.enseignant = s, s.utilisateur
            return f(*a, **k)
        return w
    return deco
