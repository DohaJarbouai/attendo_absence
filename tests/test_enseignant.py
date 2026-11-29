import sys, os; sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import pytest
from datetime import date
from cryptography.fernet import Fernet
from werkzeug.security import generate_password_hash
from app import create_app
from models import db, Enseignant, Etudiant, Filiere, Presence

IMG = ["data:image/jpeg;base64,AAAA"] * 4

@pytest.fixture
def app():
    a = create_app(dict(TESTING=True, FACE_DEV=True, LIVENESS_TEST_BYPASS=True, SQLALCHEMY_DATABASE_URI="sqlite://", FACE_KEY=Fernet.generate_key(), SECRET_KEY="t"))
    with a.app_context():
        for i, e in enumerate(("b@e.ma", "c@e.ma")):
            db.session.add(Enseignant(nom="Benali", prenom=f"Pr{i}", email=e, mot_de_passe_hash=generate_password_hash("Enseignant1")))
        db.session.commit()
    return a

def prof(app, email="b@e.ma"):
    c = app.test_client()
    r = c.post("/connexion", data=dict(role="enseignant", email=email, password="Enseignant1"))
    assert r.status_code == 302 and r.location == "/enseignant"
    return c

def etudiant(app, n, filiere="IL1"):
    c = app.test_client()
    assert c.post("/api/etudiants/inscription", json=dict(prenom=f"E{n}", nom="Test", matricule=f"GL-2026-0{n}", email=f"e{n}@e.ma",
                  password="MotDePasse1", filiere=filiere, visage=IMG, consentement=True)).status_code == 201
    assert c.post("/connexion", data=dict(role="etudiant", email=f"e{n}@e.ma", password="MotDePasse1")).status_code == 302
    return c

def seance(c, **o):
    d = dict(filieres=["IL1"], date=date.today().isoformat(), debut="08:30", fin="10:30"); d.update(o)
    return c.post("/api/seances", json=d)

def test_acces_enseignant_protege(app):
    c = app.test_client()
    assert c.get("/enseignant").status_code == 302 and c.get("/enseignant").location == "/connexion"
    for m, u in [("post", "/api/seances"), ("get", "/api/seances/en-cours"), ("get", "/api/seances/1/qr"),
                 ("get", "/api/seances/1/presences"), ("post", "/api/seances/1/terminer"), ("post", "/api/seuil")]:
        assert getattr(c, m)(u).status_code == 401

def test_etudiant_ne_peut_pas_utiliser_l_api_enseignant(app):
    e = etudiant(app, 1)
    assert e.post("/api/seances", json={}).status_code == 403 and e.get("/enseignant").status_code == 302

def test_connexion_enseignant_et_page(app):
    c = prof(app); r = c.get("/enseignant")
    assert r.status_code == 200 and b"Pr0 Benali" in r.data and b'value="IL1"' in r.data
    assert app.test_client().post("/connexion", data=dict(role="enseignant", email="b@e.ma", password="faux")).status_code == 401

def test_creation_seance_validation(app):
    c = prof(app)
    assert seance(c, filieres=[]).status_code == 422
    assert seance(c, filieres=["IL1", "IL2", "SITCN1"]).status_code == 422
    assert seance(c, filieres=["XXX"]).status_code == 422
    assert seance(c, debut="10:00", fin="09:00").status_code == 422
    assert seance(c, date="n'importe quoi").status_code == 422
    r = seance(c, filieres=["IL1", "IL2"]); assert r.status_code == 201 and r.get_json()["seance"]["filieres"] == ["IL1", "IL2"]
    assert seance(c).status_code == 409          # une seule séance en cours
    assert c.get("/api/seances/en-cours").get_json()["seance"]["id"] == r.get_json()["seance"]["id"]

def test_parcours_complet_qr_presence_cloture(app):
    c = prof(app); sid = seance(c).get_json()["seance"]["id"]
    e1, e2 = etudiant(app, 1), etudiant(app, 2); etudiant(app, 3, "SITCN1")
    jeton = c.get(f"/api/seances/{sid}/qr").get_json()["jeton"]
    assert e1.post("/api/visage/verification", json=dict(images=IMG)).status_code == 200
    assert e1.post("/api/presence", json=dict(jeton_qr=jeton)).status_code == 201     # le QR de l'enseignant est accepté
    p = c.get(f"/api/seances/{sid}/presences").get_json()
    assert p["presents"] == 1 and p["total"] == 2 and p["derniers"][0]["nom"] == "E1 Test"   # SITCN1 non compté
    r = c.post(f"/api/seances/{sid}/terminer").get_json()
    assert [a["nom"] for a in r["absents"]] == ["E2 Test"] and r["absents"][0]["heures_absence"] == 2.0
    with app.app_context(): assert Presence.query.filter_by(statut="absent").count() == 1
    assert c.post(f"/api/seances/{sid}/terminer").status_code == 409
    assert c.get(f"/api/seances/{sid}/qr").status_code == 409                                 # plus de QR après clôture
    e2.post("/api/visage/verification", json=dict(images=IMG))
    assert e2.post("/api/presence", json=dict(jeton_qr=jeton)).status_code in (400, 409)       # séance fermée

def test_seuil_atteint(app):
    c = prof(app); assert c.post("/api/seuil", json=dict(heures=2)).get_json()["heures"] == 2
    etudiant(app, 1); sid = seance(c).get_json()["seance"]["id"]
    assert c.post(f"/api/seances/{sid}/terminer").get_json()["absents"][0]["seuil_atteint"] is True   # 2 h >= 2 h
    for bad in (0, -1, 500, "6", None, True): assert c.post("/api/seuil", json=dict(heures=bad)).status_code == 422

def test_une_seance_est_privee_a_son_enseignant(app):
    a, b = prof(app), prof(app, "c@e.ma"); sid = seance(a).get_json()["seance"]["id"]
    for m, u in [("get", f"/api/seances/{sid}/qr"), ("get", f"/api/seances/{sid}/presences"), ("post", f"/api/seances/{sid}/terminer")]:
        assert getattr(b, m)(u).status_code == 404
