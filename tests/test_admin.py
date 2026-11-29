import sys, os; sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import pytest
from datetime import date, time
from cryptography.fernet import Fernet
from werkzeug.security import generate_password_hash
from app import create_app
from models import db, Administrateur, Enseignant, Etudiant, Filiere, Seance, Presence, Utilisateur

@pytest.fixture
def app():
    a = create_app(dict(TESTING=True, SQLALCHEMY_DATABASE_URI="sqlite://", FACE_KEY=Fernet.generate_key(), SECRET_KEY="t"))
    with a.app_context():
        db.session.add(Administrateur(nom="Admin", prenom="Ad", email="admin@ecole.ma", mot_de_passe_hash=generate_password_hash("Admin12345")))
        db.session.commit()
    return a

@pytest.fixture
def admin(app):
    c = app.test_client()
    r = c.post("/connexion", data=dict(role="administrateur", email="admin@ecole.ma", password="Admin12345"))
    assert r.status_code == 302 and r.location == "/admin"
    return c

def user(**o):
    d = dict(prenom="Amina", nom="El Idrissi", email="amina@ecole.ma", role="etudiant", matricule="GL-2026-01", filiere="IL1"); d.update(o); return d

# ---------- accès ----------
def test_admin_exige_session(app):
    c = app.test_client()
    assert c.get("/admin").status_code == 302 and c.get("/admin").location == "/connexion"
    for m, u in [("get", "/api/admin/utilisateurs"), ("post", "/api/admin/utilisateurs"), ("get", "/api/admin/filieres"),
                 ("post", "/api/admin/filieres"), ("delete", "/api/admin/filieres/1"), ("delete", "/api/admin/utilisateurs/1")]:
        assert getattr(c, m)(u).status_code == 401

def test_connexion_admin_mauvais_mot_de_passe(app):
    r = app.test_client().post("/connexion", data=dict(role="administrateur", email="admin@ecole.ma", password="faux"))
    assert r.status_code == 401

def test_un_etudiant_ne_peut_pas_se_connecter_comme_admin(app, admin):
    admin.post("/api/admin/utilisateurs", json=user(password="MotDePasse1"))
    c = app.test_client()
    assert c.post("/connexion", data=dict(role="administrateur", email="amina@ecole.ma", password="MotDePasse1")).status_code == 401

def test_etudiant_connecte_refuse_sur_api_admin(app, admin):
    admin.post("/api/admin/utilisateurs", json=user(password="MotDePasse1"))
    c = app.test_client(); assert c.post("/connexion", data=dict(role="etudiant", email="amina@ecole.ma", password="MotDePasse1")).status_code == 302
    assert c.get("/api/admin/utilisateurs").status_code == 403 and c.post("/api/admin/filieres", json=dict(code="X1", nom="Xx")).status_code == 403
    assert c.get("/admin").status_code == 302

# ---------- comptes ----------
def test_creation_etudiant_mot_de_passe_genere_et_connexion(app, admin):
    r = admin.post("/api/admin/utilisateurs", json=user()); j = r.get_json()
    assert r.status_code == 201 and j["utilisateur"]["filiere"] == "IL1" and len(j["mot_de_passe_temporaire"]) >= 8
    with app.app_context():
        u = Etudiant.query.one(); assert u.mot_de_passe_hash != j["mot_de_passe_temporaire"] and u.donnees_faciales is None
    c = app.test_client()
    assert c.post("/connexion", data=dict(role="etudiant", email="amina@ecole.ma", password=j["mot_de_passe_temporaire"])).location == "/etudiant"
    # pas de visage enregistré : la vérification est refusée proprement (pas d'erreur 500)
    r = c.post("/api/visage/verification", json={"images": ["data:image/jpeg;base64,AAAA"] * 4})
    assert r.status_code == 403 and "visage" in r.get_json()["erreur"].lower()

def test_creation_enseignant_et_admin_avec_mot_de_passe_choisi(app, admin):
    r = admin.post("/api/admin/utilisateurs", json=user(role="enseignant", email="b@ecole.ma", matricule="", filiere=""))
    assert r.status_code == 201
    r = admin.post("/api/admin/utilisateurs", json=user(role="administrateur", email="a2@ecole.ma", password="Secret1234"))
    assert r.status_code == 201 and r.get_json()["mot_de_passe_temporaire"] is None
    with app.app_context(): assert Enseignant.query.count() == 1 and Administrateur.query.count() == 2

def test_creation_refus(app, admin):
    for corps in [user(role="x"), user(prenom=""), user(email="pasunemail"), user(password="court"), user(filiere="XX"), user(filiere=""), user(matricule="a")]:
        assert admin.post("/api/admin/utilisateurs", json=corps).status_code == 422, corps
    assert admin.post("/api/admin/utilisateurs", data="role=etudiant").status_code == 422   # pas de JSON
    assert admin.post("/api/admin/utilisateurs", json=user()).status_code == 201
    assert admin.post("/api/admin/utilisateurs", json=user(matricule="AUTRE-1", email="AMINA@ecole.ma")).status_code == 409   # email, insensible à la casse
    assert admin.post("/api/admin/utilisateurs", json=user(email="autre@ecole.ma")).status_code == 409                      # matricule

def test_liste_et_filtre(admin):
    admin.post("/api/admin/utilisateurs", json=user()); admin.post("/api/admin/utilisateurs", json=user(role="enseignant", email="b@ecole.ma"))
    tous = admin.get("/api/admin/utilisateurs").get_json()["utilisateurs"]
    assert {u["role"] for u in tous} == {"administrateur", "etudiant", "enseignant"} and all("mot_de_passe_hash" not in u for u in tous)
    assert [u["email"] for u in admin.get("/api/admin/utilisateurs?role=etudiant").get_json()["utilisateurs"]] == ["amina@ecole.ma"]
    assert admin.get("/api/admin/utilisateurs?role=zzz").status_code == 422

def test_suppression(app, admin):
    uid = admin.post("/api/admin/utilisateurs", json=user()).get_json()["utilisateur"]["id"]
    assert admin.delete(f"/api/admin/utilisateurs/{uid}").status_code == 200
    assert admin.delete(f"/api/admin/utilisateurs/{uid}").status_code == 404
    with app.app_context(): moi = Administrateur.query.one().id
    assert admin.delete(f"/api/admin/utilisateurs/{moi}").status_code == 409   # pas d'auto-suppression

def test_suppression_refusee_si_historique(app, admin):
    e = admin.post("/api/admin/utilisateurs", json=user(role="enseignant", email="b@ecole.ma")).get_json()["utilisateur"]["id"]
    s = admin.post("/api/admin/utilisateurs", json=user()).get_json()["utilisateur"]["id"]
    with app.app_context():
        q = Seance(enseignant_id=e, date=date.today(), heure_debut=time(8), heure_fin=time(10), filieres=[Filiere.query.filter_by(code="IL1").one()])
        db.session.add(q); db.session.flush(); db.session.add(Presence(etudiant_id=s, seance_id=q.id)); db.session.commit()
    assert admin.delete(f"/api/admin/utilisateurs/{e}").status_code == 409 and admin.delete(f"/api/admin/utilisateurs/{s}").status_code == 409

def test_suppression_ferme_les_sessions_de_l_utilisateur(app, admin):
    r = admin.post("/api/admin/utilisateurs", json=user(password="MotDePasse1")); uid = r.get_json()["utilisateur"]["id"]
    c = app.test_client(); c.post("/connexion", data=dict(role="etudiant", email="amina@ecole.ma", password="MotDePasse1"))
    assert c.get("/api/etudiant/moi").status_code == 200
    assert admin.delete(f"/api/admin/utilisateurs/{uid}").status_code == 200
    assert c.get("/api/etudiant/moi").status_code == 401

# ---------- filières ----------
def test_filieres_creation_liste_suppression(admin):
    r = admin.post("/api/admin/filieres", json=dict(code="essai3", nom="Programme de test")); j = r.get_json()
    assert r.status_code == 201 and j["filiere"]["code"] == "ESSAI3"
    liste = admin.get("/api/admin/filieres").get_json()["filieres"]
    assert {"IL1", "IL2", "SITCN1", "ESSAI3"} <= {f["code"] for f in liste}
    assert admin.delete(f"/api/admin/filieres/{j['filiere']['id']}").status_code == 200
    assert admin.delete(f"/api/admin/filieres/{j['filiere']['id']}").status_code == 404

def test_filieres_refus(admin):
    assert admin.post("/api/admin/filieres", json=dict(code="", nom="Ok")).status_code == 422
    assert admin.post("/api/admin/filieres", json=dict(code="A B", nom="Ok")).status_code == 422
    assert admin.post("/api/admin/filieres", json=dict(code="ZZ", nom="x")).status_code == 422
    assert admin.post("/api/admin/filieres", json=dict(code="il1", nom="Autre")).status_code == 409                # code déjà pris
    assert admin.post("/api/admin/filieres", json=dict(code="NEW", nom="INGÉNIERIE LOGICIELLE — 1RE ANNÉE")).status_code == 409     # nom déjà pris

def test_filiere_non_supprimable_si_etudiants_ou_seances(app, admin):
    admin.post("/api/admin/utilisateurs", json=user())
    fl = {f["code"]: f for f in admin.get("/api/admin/filieres").get_json()["filieres"]}
    assert fl["IL1"]["etudiants"] == 1 and admin.delete(f"/api/admin/filieres/{fl['IL1']['id']}").status_code == 409
    e = admin.post("/api/admin/utilisateurs", json=user(role="enseignant", email="b@ecole.ma")).get_json()["utilisateur"]["id"]
    with app.app_context():
        db.session.add(Seance(enseignant_id=e, date=date.today(), heure_debut=time(8), heure_fin=time(10), filieres=[db.session.get(Filiere, fl["SITCN1"]["id"])])); db.session.commit()
    assert admin.delete(f"/api/admin/filieres/{fl['SITCN1']['id']}").status_code == 409
    assert admin.delete(f"/api/admin/filieres/{fl['IL2']['id']}").status_code == 200   # filière vide : OK
