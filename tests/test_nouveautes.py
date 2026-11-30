"""Tests des fonctionnalités ajoutées : historique, statistiques, email de seuil, clôture automatique, visage après connexion, modifications."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import pytest
from datetime import date, time, timedelta
from cryptography.fernet import Fernet
from werkzeug.security import generate_password_hash
from app import create_app
from mailer import mail
from models import db, Administrateur, Enseignant, Filiere, Seance, Presence

IMG = ["data:image/jpeg;base64,AAAA"] * 4

def fabrique(**cfg):
    a = create_app(dict(TESTING=True, FACE_DEV=True, LIVENESS_TEST_BYPASS=True, SQLALCHEMY_DATABASE_URI="sqlite://", FACE_KEY=Fernet.generate_key(), SECRET_KEY="t", **cfg))
    with a.app_context():
        db.session.add(Administrateur(nom="Admin", prenom="Ad", email="admin@ecole.ma", mot_de_passe_hash=generate_password_hash("Admin12345")))
        db.session.add(Enseignant(nom="Benali", prenom="Pr", email="b@e.ma", mot_de_passe_hash=generate_password_hash("Enseignant1")))
        db.session.commit()
    return a

@pytest.fixture
def app(): return fabrique()

@pytest.fixture
def app_auto(): return fabrique(AUTO_CLOTURE=True)   # clôture automatique activée

def login(app, role, email, pwd):
    c = app.test_client(); r = c.post("/connexion", data=dict(role=role, email=email, password=pwd)); assert r.status_code == 302; return c
def admin(app): return login(app, "administrateur", "admin@ecole.ma", "Admin12345")
def prof(app): return login(app, "enseignant", "b@e.ma", "Enseignant1")

def etudiant(app, n, filiere="IL1"):
    c = app.test_client()
    assert c.post("/api/etudiants/inscription", json=dict(prenom=f"E{n}", nom="Test", matricule=f"GL-2026-0{n}", email=f"e{n}@e.ma",
                  password="MotDePasse1", filiere=filiere, visage=IMG, consentement=True)).status_code == 201
    assert c.post("/connexion", data=dict(role="etudiant", email=f"e{n}@e.ma", password="MotDePasse1")).status_code == 302
    return c

def seance(c, **o):
    d = dict(filieres=["IL1"], date=date.today().isoformat(), debut="08:30", fin="10:30"); d.update(o)
    return c.post("/api/seances", json=d)

def scenario(app, seuil=None):
    """Séance de 2 h pour IL1 : E1 présent, E2 absent (pas encore clôturée)."""
    p = prof(app)
    if seuil: assert p.post("/api/seuil", json=dict(heures=seuil)).status_code == 200
    sid = seance(p).get_json()["seance"]["id"]
    e1, _ = etudiant(app, 1), etudiant(app, 2)
    jeton = p.get(f"/api/seances/{sid}/qr").get_json()["jeton"]
    assert e1.post("/api/visage/verification", json=dict(images=IMG)).status_code == 200
    assert e1.post("/api/presence", json=dict(jeton_qr=jeton)).status_code == 201
    return p, sid

# ---------- historique (EF-11, RG-06) ----------
def test_historique_filtres_et_csv(app):
    p, sid = scenario(app); assert p.post(f"/api/seances/{sid}/terminer").status_code == 200
    a = admin(app)
    j = a.get("/api/admin/historique").get_json()
    assert j["total"] == 2 and {l["statut"] for l in j["lignes"]} == {"present", "absent"}
    j = a.get("/api/admin/historique?statut=absent").get_json()
    assert j["total"] == 1 and j["lignes"][0]["etudiant"] == "E2 Test"
    assert a.get("/api/admin/historique?q=E1").get_json()["total"] == 1
    assert a.get("/api/admin/historique?filiere=SITCN1").get_json()["total"] == 0
    assert a.get("/api/admin/historique?du=2999-01-01").get_json()["total"] == 0
    r = a.get("/api/admin/historique.csv")
    assert r.status_code == 200 and r.data.startswith("\ufeff".encode()) and b"Absent" in r.data
    assert p.get("/api/admin/historique").status_code == 403           # l'enseignant n'a pas accès (RG-06)
    assert app.test_client().get("/api/admin/statistiques").status_code == 401

# ---------- statistiques + email d'avertissement (US06, US10) ----------
def test_statistiques_et_email_de_seuil(app):
    import mailer
    from models import EmailAvertissement
    p, sid = scenario(app, seuil=2)      # la séance dure 2 h : l'absent atteint exactement le seuil
    with mail.record_messages() as boite:
        r = p.post(f"/api/seances/{sid}/terminer").get_json()
        assert r["absents"][0]["email_envoye"] is False
        assert r["absents"][0]["email_statut"] == "en_attente"
        with app.app_context():
            assert mailer.traiter_attente()["envoyes"] == 1
            assert EmailAvertissement.query.one().statut == "envoye"
    assert r["absents"][0]["seuil_atteint"] is True
    assert len(boite) == 1 and boite[0].recipients == ["e2@e.ma"]
    s = admin(app).get("/api/admin/statistiques").get_json(); k = s["kpis"]
    assert k["etudiants"] == 2 and k["taux_absence_moyen"] == 50.0 and k["alertes_seuil"] == 1 and k["seances_mois"] >= 1
    assert {f["code"]: f["taux"] for f in s["par_filiere"]}["IL1"] == 50.0 and len(s["hebdo"]) == 1

def test_pas_d_email_sous_le_seuil(app):
    p, sid = scenario(app, seuil=10)
    with mail.record_messages() as boite:
        r = p.post(f"/api/seances/{sid}/terminer").get_json()
    assert r["absents"][0]["email_envoye"] is False and len(boite) == 0

# ---------- EF-10 : clôture automatique ----------
def test_cloture_automatique_a_l_heure_de_fin(app_auto):
    e = etudiant(app_auto, 1)
    with app_auto.app_context():
        ens = Enseignant.query.one()
        s = Seance(enseignant_id=ens.id, date=date.today() - timedelta(days=1), heure_debut=time(8), heure_fin=time(10),
                   filieres=[Filiere.query.filter_by(code="IL1").one()])
        db.session.add(s); db.session.commit(); sid = s.id
    assert e.post("/api/visage/verification", json=dict(images=IMG)).status_code == 200
    jeton = e.get(f"/api/dev/qr/{sid}").get_json()["jeton"]
    r = e.post("/api/presence", json=dict(jeton_qr=jeton))
    assert r.status_code == 400                                         # séance terminée : scan refusé
    with app_auto.app_context():
        assert db.session.get(Seance, sid).statut == "terminee"
        assert Presence.query.filter_by(seance_id=sid, statut="absent").count() == 1   # absents calculés automatiquement
    assert seance(prof(app_auto), date=(date.today() - timedelta(days=1)).isoformat()).status_code == 422   # pas de séance dans le passé

# ---------- EF-02 : visage enregistré après connexion ----------
def test_visage_pour_compte_cree_par_admin(app):
    a = admin(app)
    r = a.post("/api/admin/utilisateurs", json=dict(prenom="Sara", nom="Alami", email="sara@e.ma", role="etudiant", matricule="GL-2026-77", filiere="IL1", password="MotDePasse1"))
    assert r.status_code == 201; uid = r.get_json()["utilisateur"]["id"]
    c = login(app, "etudiant", "sara@e.ma", "MotDePasse1")
    assert c.post("/api/visage/verification", json=dict(images=IMG)).status_code == 403
    assert c.post("/api/visage/enregistrement", json=dict(images=IMG)).status_code == 422                       # consentement manquant
    assert c.post("/api/visage/enregistrement", json=dict(images=IMG, consentement=True)).status_code == 201
    assert c.post("/api/visage/verification", json=dict(images=IMG)).status_code == 200
    assert c.post("/api/visage/enregistrement", json=dict(images=IMG, consentement=True)).status_code == 409    # déjà enregistré
    assert a.delete(f"/api/admin/utilisateurs/{uid}/visage").status_code == 200                                 # l'admin réinitialise
    assert c.post("/api/visage/enregistrement", json=dict(images=IMG, consentement=True)).status_code == 201

# ---------- US13 / US14 : modifier comptes et filières ----------
def test_modifier_compte_et_filiere(app):
    a = admin(app)
    uid = a.post("/api/admin/utilisateurs", json=dict(prenom="Sara", nom="Alami", email="sara@e.ma", role="etudiant", matricule="GL-2026-77", filiere="IL1")).get_json()["utilisateur"]["id"]
    r = a.put(f"/api/admin/utilisateurs/{uid}", json=dict(nom="Alaoui", filiere="IL2")).get_json()
    assert r["utilisateur"]["nom"] == "Alaoui" and r["utilisateur"]["filiere"] == "IL2"
    assert a.put(f"/api/admin/utilisateurs/{uid}", json=dict(email="pas-un-email")).status_code == 422
    assert a.put(f"/api/admin/utilisateurs/{uid}", json=dict(email="admin@ecole.ma")).status_code == 409
    assert len(a.put(f"/api/admin/utilisateurs/{uid}", json=dict(generer_mot_de_passe=True)).get_json()["mot_de_passe_temporaire"]) >= 8
    assert a.put("/api/admin/utilisateurs/9999", json={}).status_code == 404
    fid = next(f["id"] for f in a.get("/api/admin/filieres").get_json()["filieres"] if f["code"] == "IL1")
    assert a.put(f"/api/admin/filieres/{fid}", json=dict(nom="Ingénierie logicielle (test)")).status_code == 200
    assert a.put(f"/api/admin/filieres/{fid}", json=dict(code="IL2")).status_code == 409   # code déjà pris
