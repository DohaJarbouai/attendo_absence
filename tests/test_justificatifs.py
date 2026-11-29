import io
from datetime import date, time

import pytest
from cryptography.fernet import Fernet
from PIL import Image
from werkzeug.security import generate_password_hash

from app import create_app
from models import db, Enseignant, Etudiant, Filiere, JustificatifAbsence, Presence, Seance


@pytest.fixture
def app():
    app = create_app(dict(TESTING=True, SQLALCHEMY_DATABASE_URI="sqlite://",
                          SECRET_KEY="test-justificatifs", FACE_KEY=Fernet.generate_key()))
    with app.app_context():
        filiere = Filiere.query.filter_by(code="IL1").one()
        mot_de_passe_hash = generate_password_hash("Test12345")
        commun = dict(nom="Test", mot_de_passe_hash=mot_de_passe_hash)
        enseignant = Enseignant(prenom="Hana", email="prof@ecole.test", **commun)
        autre_enseignant = Enseignant(prenom="Younes", email="autre-prof@ecole.test", **commun)
        etudiant = Etudiant(prenom="Lina", email="lina@ecole.test", matricule="GL-01", filiere=filiere, **commun)
        autre_etudiant = Etudiant(prenom="Amine", email="amine@ecole.test", matricule="GL-02", filiere=filiere, **commun)
        db.session.add_all([enseignant, autre_enseignant, etudiant, autre_etudiant])
        db.session.flush()
        seance = Seance(enseignant_id=enseignant.id, date=date(2026, 11, 4), heure_debut=time(8),
                        heure_fin=time(10), statut="terminee", filieres=[filiere])
        db.session.add(seance)
        db.session.flush()
        absence = Presence(etudiant_id=etudiant.id, seance_id=seance.id, statut="absent")
        presence = Presence(etudiant_id=autre_etudiant.id, seance_id=seance.id, statut="present")
        db.session.add_all([absence, presence])
        db.session.flush()
        app.config.update(ABSENCE_ID=absence.id, PRESENCE_ID=presence.id)
        db.session.commit()
    return app


def connecter(app, role, email):
    client = app.test_client()
    assert client.post("/connexion", data=dict(role=role, email=email, password="Test12345")).status_code == 302
    assert client.get(f"/{role}").status_code == 200
    with client.session_transaction() as session:
        return client, session["justificatif_csrf"]


def depot(client, url, csrf, contenu, nom="document.pdf"):
    return client.post(url, data={"csrf_token": csrf, "document": (io.BytesIO(contenu), nom)},
                       follow_redirects=True)


@pytest.mark.parametrize(("decision", "libelle"), [("accepte", "Justifiée"), ("refuse", "Refusée")])
def test_depot_lecture_et_decision(app, decision, libelle):
    etudiant, csrf = connecter(app, "etudiant", "lina@ecole.test")
    prof, csrf_prof = connecter(app, "enseignant", "prof@ecole.test")
    identifiant = app.config["ABSENCE_ID"]
    url_depot = f"/etudiant/absences/{identifiant}/justificatif"
    url_revue = f"/enseignant/justificatifs/{identifiant}"
    fichier = io.BytesIO()
    Image.new("RGB", (20, 20), "white").save(fichier, format="PDF")
    document = fichier.getvalue()

    assert "Justifier cette absence" in etudiant.get("/etudiant").get_data(as_text=True)
    html = depot(etudiant, url_depot, csrf, document).get_data(as_text=True)
    assert "Justificatif transmis" in html and ">En attente</span>" in html
    assert "déjà été déposé" in depot(etudiant, url_depot, csrf, document).get_data(as_text=True)
    assert f'{url_revue}/document' in prof.get("/enseignant").get_data(as_text=True)
    for reponse in (prof.get(f"{url_revue}/document"), etudiant.get(url_depot)):
        assert reponse.status_code == 200 and reponse.data == document
        assert reponse.headers["Content-Disposition"].startswith("attachment;")
        assert reponse.headers["Cache-Control"] == "no-store"

    assert prof.post(f"{url_revue}/decision", data={"csrf_token": csrf_prof, "decision": decision}).status_code == 303
    assert prof.post(f"{url_revue}/decision", data={"csrf_token": csrf_prof, "decision": "accepte"}).status_code == 303
    html = etudiant.get("/etudiant").get_data(as_text=True)
    assert f">{libelle}</span>" in html and "<strong>2 h</strong>" in html
    with app.app_context():
        assert db.session.get(Presence, identifiant).statut == "absent"
        assert db.session.get(JustificatifAbsence, identifiant).statut == decision


def test_depot_prive_et_formulaires_proteges(app):
    etudiant, csrf = connecter(app, "etudiant", "lina@ecole.test")
    autre_etudiant, autre_csrf = connecter(app, "etudiant", "amine@ecole.test")
    autre_prof, autre_csrf_prof = connecter(app, "enseignant", "autre-prof@ecole.test")
    prof, _ = connecter(app, "enseignant", "prof@ecole.test")
    identifiant = app.config["ABSENCE_ID"]
    url_depot = f"/etudiant/absences/{identifiant}/justificatif"
    url_revue = f"/enseignant/justificatifs/{identifiant}"
    fichier = io.BytesIO()
    Image.new("RGB", (16, 16), "white").save(fichier, format="PNG")
    document = fichier.getvalue()

    assert depot(etudiant, url_depot, "invalide", document).status_code == 403
    assert depot(autre_etudiant, url_depot, autre_csrf, document).status_code == 404
    assert depot(autre_etudiant, f"/etudiant/absences/{app.config['PRESENCE_ID']}/justificatif", autre_csrf, document).status_code == 404
    assert "PDF, JPEG ou PNG lisible" in depot(etudiant, url_depot, csrf, b"<html>pas un PDF</html>").get_data(as_text=True)
    assert "1,8 Mo" in depot(etudiant, url_depot, csrf, b"x" * 1_800_001).get_data(as_text=True)
    assert "Justificatif transmis" in depot(etudiant, url_depot, csrf, document, "scan.png").get_data(as_text=True)
    assert autre_etudiant.get(url_depot).status_code == 404
    assert autre_prof.get(f"{url_revue}/document").status_code == 404
    assert autre_prof.post(f"{url_revue}/decision", data={"csrf_token": autre_csrf_prof, "decision": "accepte"}).status_code == 404
    assert prof.post(f"{url_revue}/decision", data={"decision": "accepte"}).status_code == 403
    assert app.test_client().get(f"{url_revue}/document").status_code == 302
