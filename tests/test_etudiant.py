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
    d = dict(prenom="Amina", nom="El Idrissi", matricule="GL-2026-01", email="amina@ecole.ma", password="MotDePasse1", filiere="IL1", visage=IMG, consentement=True)
    d.update(o); return d

@pytest.fixture
def app():
    a = create_app(dict(TESTING=True, FACE_DEV=True, LIVENESS_TEST_BYPASS=True, SQLALCHEMY_DATABASE_URI="sqlite://", FACE_KEY=Fernet.generate_key(), SECRET_KEY="t"))
    with a.app_context():
        e = Enseignant(nom="B", prenom="P", email="b@e.ma", mot_de_passe_hash="x"); db.session.add(e); db.session.flush()
        for codes in (["IL1"], ["SITCN1"]):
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

def test_historique_affiche_uniquement_les_seances_de_l_etudiant_connecte(app):
    client = connecte(app)
    autre_client = connecte(app, email="autre@ecole.ma", matricule="GL-2026-02")
    with app.app_context():
        etudiant = Etudiant.query.filter_by(email="amina@ecole.ma").one()
        autre = Etudiant.query.filter_by(email="autre@ecole.ma").one()
        enseignant = Enseignant.query.one()
        seance_presente = Seance(enseignant_id=enseignant.id, date=date(2026, 9, 8),
                                 heure_debut=time(8, 30), heure_fin=time(10, 30))
        seance_absente = Seance(enseignant_id=enseignant.id, date=date(2026, 9, 10),
                                heure_debut=time(8), heure_fin=time(9, 30), statut="terminee")
        seance_autre = Seance(enseignant_id=enseignant.id, date=date(2026, 9, 11),
                              heure_debut=time(8), heure_fin=time(10), statut="terminee")
        db.session.add_all([seance_presente, seance_absente, seance_autre]); db.session.flush()
        db.session.add_all([
            Presence(etudiant_id=etudiant.id, seance_id=seance_presente.id, statut="present"),
            Presence(etudiant_id=etudiant.id, seance_id=seance_absente.id, statut="absent"),
            Presence(etudiant_id=autre.id, seance_id=seance_autre.id, statut="absent"),
        ])
        db.session.commit()
        autre_id = autre.id

    reponse = client.get(f"/etudiant?etudiant_id={autre_id}")
    assert reponse.status_code == 200
    assert reponse.headers["Cache-Control"] == "no-store"
    html = reponse.get_data(as_text=True)
    assert "Mon historique de présence" in html
    assert "1 h 30 min" in html
    assert "08:30–10:30" in html and "P B" in html
    assert ">Présent</span>" in html and ">Absent</span>" in html
    assert html.index("10/09/2026") < html.index("08/09/2026")
    assert "11/09/2026" not in html
    autre_html = autre_client.get("/etudiant").get_data(as_text=True)
    assert "11/09/2026" in autre_html and "10/09/2026" not in autre_html

def test_historique_vide(app):
    html = connecte(app).get("/etudiant").get_data(as_text=True)
    assert "Aucune présence ni absence enregistrée pour le moment." in html
    assert "<strong>0 h</strong>" in html

def test_presence_sans_visage_refusee_RG05(app):
    c = connecte(app)
    r = c.post("/api/presence", json={"jeton_qr": emettre_jeton(1)})
    assert r.status_code == 403 and r.json["code"] == "visage_requis"

def test_gabarit_demo_refuse_en_mode_reel(app):
    client = connecte(app)
    app.config["FACE_DEV"] = False

    defi = client.post("/api/visage/defi", json={})
    assert defi.status_code == 403 and defi.json["code"] == "gabarit_incompatible"
    verification = client.post("/api/visage/verification", json={"images": IMG})
    assert verification.status_code == 403
    assert "réinitialiser" in verification.json["erreur"]
    presence = client.post("/api/presence", json={"jeton_qr": emettre_jeton(1)})
    assert presence.status_code == 403 and presence.json["code"] == "visage_requis"

@pytest.fixture
def gabarits_distincts(app, monkeypatch):
    import numpy as np
    import face
    import liveness

    def encodages(frames):
        vecteur = np.zeros(128, dtype=np.float32)
        if frames[0] == "autre":
            vecteur[1] = 1
        elif frames[0] == "meme-visage-autre-capture":
            vecteur[:2] = (.96, .28)
        else:
            vecteur[0] = 1
        return np, np.stack([vecteur] * len(frames))

    app.config.update(FACE_DEV=False, LIVENESS_TEST_BYPASS=False)
    monkeypatch.setattr(face, "_analyser", encodages)
    monkeypatch.setattr(liveness, "verifier", lambda frames, actions: (True, None))


def test_inscription_refuse_un_visage_deja_associe(app, gabarits_distincts):
    connecte(app)
    reponse = app.test_client().post("/api/etudiants/inscription", json=corps(
        email="doublon@ecole.ma", matricule="DOUBLON-1", visage=["meme-visage-autre-capture"] * 6))
    assert reponse.status_code == 409 and reponse.json["code"] == "visage_deja_associe"
    with app.app_context():
        assert Etudiant.query.count() == 1


def test_pointage_lie_au_visage_du_compte_et_refuse_les_anciens_doublons(app, gabarits_distincts):
    premier = connecte(app)
    second = connecte(app, email="second@ecole.ma", matricule="SECOND-1", visage=["autre"] * 6)
    qr = {"jeton_qr": emettre_jeton(1)}

    def verifier(client, image):
        defi = client.post("/api/visage/defi", json={})
        assert defi.status_code == 201
        return client.post("/api/visage/verification", json={"defi": defi.json["defi"], "images": [image] * 6})

    assert verifier(premier, "original").status_code == 200
    assert premier.post("/api/presence", json=qr).status_code == 201
    refus = verifier(second, "meme-visage-autre-capture")
    assert refus.status_code == 403 and refus.json["code"] == "identite_non_validee"
    assert second.post("/api/presence", json=qr).json["code"] == "visage_requis"
    assert verifier(second, "autre").status_code == 200
    assert second.post("/api/presence", json=qr).status_code == 201

    with app.app_context():
        original = Etudiant.query.filter_by(email="amina@ecole.ma").one()
        autre = Etudiant.query.filter_by(email="second@ecole.ma").one()
        autre.donnees_faciales = original.donnees_faciales
        db.session.commit()

    for client in (premier, second):
        refus = verifier(client, "original")
        assert refus.status_code == 403 and refus.json["code"] == "visage_deja_associe"
        assert client.post("/api/presence", json=qr).json["code"] == "visage_requis"


def test_enregistrement_depuis_le_tableau_de_bord_refuse_un_visage_deja_associe(app, gabarits_distincts):
    connecte(app)
    with app.app_context():
        db.session.add(Etudiant(prenom="Sara", nom="Exemple", email="sara@ecole.ma",
                                matricule="SARA-1", filiere=Filiere.query.filter_by(code="IL1").one(),
                                mot_de_passe_hash=Etudiant.query.one().mot_de_passe_hash))
        db.session.commit()
    client = app.test_client()
    assert client.post("/connexion", data={"email": "sara@ecole.ma", "password": "MotDePasse1"}).status_code == 302
    reponse = client.post("/api/visage/enregistrement", json={"consentement": True, "images": ["original"] * 6})
    assert reponse.status_code == 409 and reponse.json["code"] == "visage_deja_associe"
    reponse = client.post("/api/visage/enregistrement", json={"consentement": True, "images": ["autre"] * 6})
    assert reponse.status_code == 201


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
