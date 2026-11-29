import sys, os; sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import pytest
from datetime import date, time
from cryptography.fernet import Fernet
from app import create_app
from models import db, Filiere, Enseignant, Seance, Presence, Etudiant
import security
def emettre_jeton(sid):
    with APP.app_context(): return security.emettre_jeton(sid)

IMG = ["data:image/jpeg;base64,AAAA"] * 4
def corps(**o):
    d = dict(prenom="Amina", nom="El Idrissi", matricule="GL-2026-01", email="amina@ecole.ma", password="MotDePasse1", filiere="GL1", visage=IMG, consentement=True)
    d.update(o); return d

@pytest.fixture
def app():
    a = create_app(dict(TESTING=True, LIVENESS_TEST_BYPASS=True, SQLALCHEMY_DATABASE_URI="sqlite://", FACE_KEY=Fernet.generate_key(), SECRET_KEY="t"))
    with a.app_context():
        e = Enseignant(nom="B", prenom="P", email="b@e.ma", mot_de_passe_hash="x"); db.session.add(e); db.session.flush()
        for codes in (["GL1"], ["RT1"]):
            db.session.add(Seance(enseignant_id=e.id, date=date.today(), heure_debut=time(8), heure_fin=time(10),
                                  filieres=[Filiere.query.filter_by(code=c).first() for c in codes]))
        db.session.commit()
    global APP; APP = a
    return a

def connecte(app, **o):
    c = app.test_client(); assert c.post("/api/etudiants/inscription", json=corps(**o)).status_code == 201
    r = c.post("/connexion", data=dict(role="etudiant", email=o.get("email", "amina@ecole.ma"), password="MotDePasse1"))
    assert r.status_code == 302 and r.location == "/etudiant"; return c

def visage(c): assert c.post("/api/visage/verification", json={"images": IMG}).status_code == 200

def test_inscription_valide_et_visage_chiffre(app):
    connecte(app)
    with app.app_context():
        u = Etudiant.query.one()
        assert u.mot_de_passe_hash != "MotDePasse1" and u.donnees_faciales != b"DEV"   # ni mot de passe ni gabarit en clair
        assert security.fernet().decrypt(u.donnees_faciales) == b"DEV"                 # déchiffrable seulement avec la clé
        assert u.consentement_visage_le is not None

@pytest.mark.parametrize("consentement", ["absent", False, None, "true", "false", 1, 0, [], {}])
def test_inscription_exige_un_consentement_booleen_explicite(app, monkeypatch, consentement):
    import face
    def ne_pas_traiter_le_visage(_):
        pytest.fail("Les données faciales ne doivent pas être traitées sans consentement.")
    monkeypatch.setattr(face, "enroller", ne_pas_traiter_le_visage)
    payload = corps()
    payload.pop("consentement", None)
    if consentement != "absent":
        payload["consentement"] = consentement
    r = app.test_client().post("/api/etudiants/inscription", json=payload)
    assert r.status_code == 422
    assert "consentement" in r.json["erreur"].lower()
    with app.app_context():
        assert Etudiant.query.count() == 0

def test_inscription_refus(app):
    c = app.test_client()
    assert c.post("/api/etudiants/inscription", json=corps(password="court")).status_code == 422
    assert c.post("/api/etudiants/inscription", json=corps(visage=[])).status_code == 422
    assert c.post("/api/etudiants/inscription", json=corps(filiere="XX")).status_code == 422
    assert c.post("/api/etudiants/inscription", json=corps()).status_code == 201
    assert c.post("/api/etudiants/inscription", json=corps(matricule="AUTRE-1")).status_code == 409

def test_mauvais_mot_de_passe(app):
    c = app.test_client(); c.post("/api/etudiants/inscription", json=corps())
    assert c.post("/connexion", data=dict(role="etudiant", email="amina@ecole.ma", password="faux")).status_code == 401

def test_espace_protege(app):
    c = app.test_client()
    assert c.get("/etudiant").status_code == 302 and c.get("/api/etudiant/moi").status_code == 401

def test_presence_sans_visage_refusee_RG05(app):
    c = connecte(app)
    r = c.post("/api/presence", json={"jeton_qr": emettre_jeton(1)})
    assert r.status_code == 403 and r.json["code"] == "visage_requis"

def test_presence_ok_puis_doublon_RG02(app):
    c = connecte(app); visage(c)
    assert c.post("/api/presence", json={"jeton_qr": emettre_jeton(1)}).status_code == 201
    visage(c)
    assert c.post("/api/presence", json={"jeton_qr": emettre_jeton(1)}).status_code == 409
    with app.app_context(): assert Presence.query.count() == 1

def test_le_visage_est_redemande_apres_un_scan(app):
    c = connecte(app); visage(c); c.post("/api/presence", json={"jeton_qr": emettre_jeton(1)})
    assert c.post("/api/presence", json={"jeton_qr": emettre_jeton(1)}).json["code"] == "visage_requis"

def test_qr_expire_ou_falsifie_RG01(app):
    c = connecte(app); visage(c)
    app.config.update(QR_VALIDITY=-100, QR_TOLERANCE=0)
    assert c.post("/api/presence", json={"jeton_qr": emettre_jeton(1)}).status_code == 400
    app.config.update(QR_VALIDITY=10, QR_TOLERANCE=3)
    assert c.post("/api/presence", json={"jeton_qr": "ATT-faux"}).status_code == 400

def test_mauvaise_filiere_RG03(app):
    c = connecte(app); visage(c)
    assert c.post("/api/presence", json={"jeton_qr": emettre_jeton(2)}).status_code == 403

def test_session_unique_RG04(app):
    c1 = connecte(app); c2 = app.test_client()
    assert c2.post("/connexion", data=dict(role="etudiant", email="amina@ecole.ma", password="MotDePasse1")).status_code == 302
    assert c1.get("/api/etudiant/moi").status_code == 401 and c2.get("/api/etudiant/moi").status_code == 200

def test_session_expiree_apres_2h(app):
    c = connecte(app)
    from models import SessionActive, maintenant
    from datetime import timedelta
    with app.app_context(): s = SessionActive.query.one(); s.expire_le = maintenant() - timedelta(seconds=1); db.session.commit()
    assert c.get("/api/etudiant/moi").status_code == 401

def test_pas_de_changement_de_profil(app):
    c = connecte(app); c.post("/api/etudiants/inscription", json=corps(email="b@ecole.ma", matricule="GL-2026-02"))
    assert c.post("/connexion", data=dict(role="etudiant", email="b@ecole.ma", password="MotDePasse1")).status_code == 409

def test_blocage_apres_5_echecs(app):
    c = app.test_client(); c.post("/api/etudiants/inscription", json=corps())
    for _ in range(5): c.post("/connexion", data=dict(role="etudiant", email="amina@ecole.ma", password="x"))
    assert c.post("/connexion", data=dict(role="etudiant", email="amina@ecole.ma", password="MotDePasse1")).status_code == 429
