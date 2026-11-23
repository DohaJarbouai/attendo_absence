"""Backend administrateur : création / suppression des comptes (enseignants, étudiants, administrateurs) et des filières."""
import re, secrets
from flask import Blueprint, request, jsonify, render_template, g
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash
from models import (db, Utilisateur, Etudiant, Enseignant, Administrateur, Filiere,
                    Seance, Presence, SessionActive, seance_filiere)
from security import admin_requis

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
                filiere=codes.get(getattr(u, "filiere_id", None)), cree_le=u.cree_le.isoformat() + "Z" if u.cree_le else None)

@bp.get("/admin")
@admin_requis()
def page(): return render_template("admin.html")

# ---------- Comptes utilisateurs ----------
@bp.get("/api/admin/utilisateurs")
@admin_requis(api=True)
def liste_utilisateurs():
    q, role = Utilisateur.query, request.args.get("role")
    if role:
        if role not in ROLES: return _erreur("Rôle invalide.", 422)
        q = q.filter(Utilisateur.role == role)
    codes = {f.id: f.code for f in Filiere.query}   # une seule requête pour toutes les filières
    users = q.order_by(Utilisateur.nom, Utilisateur.prenom).all()
    return jsonify(ok=True, utilisateurs=[_utilisateur(u, codes) for u in users])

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
    effectifs = dict(db.session.query(Etudiant.filiere_id, func.count(Etudiant.id)).group_by(Etudiant.filiere_id).all())
    return jsonify(ok=True, filieres=[dict(id=f.id, code=f.code, nom=f.nom, etudiants=effectifs.get(f.id, 0))
                                      for f in Filiere.query.order_by(Filiere.code)])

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
