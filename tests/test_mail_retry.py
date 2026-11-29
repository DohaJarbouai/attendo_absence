"""US-06 : pas de faux succès et reprise durable des avertissements."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from datetime import date, time, timedelta
from threading import Event
import pytest
from werkzeug.security import generate_password_hash
from app import create_app
from models import db, Enseignant, Etudiant, Filiere, Seance, Presence, maintenant
import mailer
import services


def seed(a):
    with a.app_context():
        prof = Enseignant(prenom="Prof", nom="Test", email="prof@test.ma", max_heures_absence=2,
                          mot_de_passe_hash=generate_password_hash("Prof12345"))
        etu = Etudiant(prenom="Sara", nom="Test", email="sara@test.ma", matricule="MAIL-01",
                       filiere=Filiere.query.first(), mot_de_passe_hash="unused")
        db.session.add_all([prof, etu]); db.session.flush()
        s = Seance(enseignant_id=prof.id, date=date.today(), heure_debut=time(8), heure_fin=time(10), filieres=[etu.filiere])
        db.session.add(s); db.session.commit()
        return s.id


@pytest.fixture
def app():
    a = create_app(dict(TESTING=True, SQLALCHEMY_DATABASE_URI="sqlite://", SECRET_KEY="mail-test"))
    a.config["SEANCE_TEST"] = seed(a)
    return a


def fermer(app):
    c = app.test_client()
    c.post("/connexion", data=dict(role="enseignant", email="prof@test.ma", password="Prof12345"))
    return c.post(f'/api/seances/{app.config["SEANCE_TEST"]}/terminer')


def test_cloture_met_en_attente_sans_smtp_et_sans_faux_succes(app, monkeypatch):
    def no_smtp(_):
        pytest.fail("SMTP ne doit pas être appelé dans la requête de clôture")
    monkeypatch.setattr(mailer.mail, "send", no_smtp)
    r = fermer(app)
    assert r.status_code == 200
    a = r.json["absents"][0]
    assert a["email_envoye"] is False and a["email_statut"] == "en_attente"
    from models import EmailAvertissement
    with app.app_context():
        assert EmailAvertissement.query.one().statut == "en_attente"
        assert Presence.query.one().statut == "absent"


def test_echec_puis_reprise_et_aucun_renvoi_apres_succes(app, monkeypatch):
    from models import EmailAvertissement
    fermer(app)
    send = mailer.mail.send
    def panne(_):
        raise ConnectionError("SMTP indisponible")
    monkeypatch.setattr(mailer.mail, "send", panne)
    with app.app_context():
        assert mailer.traiter_attente()["echecs"] == 1
        message = EmailAvertissement.query.one()
        assert message.statut == "en_attente" and message.envoye_le is None
        assert message.tentatives == 1 and message.prochaine_tentative > maintenant()
        assert mailer.traiter_attente()["echecs"] == 0  # respecter le délai
        message.prochaine_tentative = maintenant() - timedelta(seconds=1)
        db.session.commit()
        monkeypatch.setattr(mailer.mail, "send", send)
        with mailer.mail.record_messages() as boite:
            assert mailer.traiter_attente()["envoyes"] == 1
            assert mailer.traiter_attente()["envoyes"] == 0
        assert len(boite) == 1 and boite[0].recipients == ["sara@test.ma"]
        db.session.refresh(message)
        assert message.statut == "envoye" and message.envoye_le is not None
        assert message.tentatives == 2


def test_absence_de_configuration_conserve_email_en_attente(app):
    from models import EmailAvertissement
    fermer(app)
    app.config.update(TESTING=False, MAIL_SERVER="")
    with app.app_context():
        assert mailer.traiter_attente()["echecs"] == 1
        assert EmailAvertissement.query.one().statut == "en_attente"


def test_cloture_et_avertissement_sont_atomiques(app, monkeypatch):
    def panne(*args):
        raise RuntimeError("Préparation impossible")
    monkeypatch.setattr(mailer, "preparer_avertissement", panne)
    with app.app_context():
        with pytest.raises(RuntimeError):
            services.cloturer(db.session.get(Seance, app.config["SEANCE_TEST"]))
        db.session.rollback()
        assert db.session.get(Seance, app.config["SEANCE_TEST"]).statut == "en_cours"
        assert Presence.query.count() == 0


def test_avertissement_survit_a_un_redemarrage(tmp_path):
    config=dict(TESTING=True, SECRET_KEY="test", SQLALCHEMY_DATABASE_URI="sqlite:///"+str(tmp_path/'emails.db'))
    first=create_app(config);sid=seed(first)
    with first.app_context():
        services.cloturer(db.session.get(Seance,sid))
        db.session.remove();db.engine.dispose()
    second=create_app(config)
    with second.app_context(), mailer.mail.record_messages() as boite:
        assert mailer.traiter_attente()["envoyes"] == 1
        assert len(boite)==1


def test_reservation_empeche_deux_workers_et_reprend_bail_expire(app):
    from models import EmailAvertissement
    fermer(app)
    with app.app_context():
        message=EmailAvertissement.query.one()
        token=mailer.reserver(message.id)
        assert token and mailer.reserver(message.id) is None
        message.prochaine_tentative=maintenant()-timedelta(seconds=1);db.session.commit()
        nouveau=mailer.reserver(message.id)
        assert nouveau and nouveau != token


def test_surveillance_traite_emails_meme_si_cloture_echoue(app, monkeypatch):
    import surveillance
    from models import EmailAvertissement
    fermer(app)
    def panne():
        raise RuntimeError("Clôture indisponible")
    monkeypatch.setattr(services,"cloturer_expirees",panne)
    class UnCycle(Event):
        def wait(self, timeout=None):
            self.set()
    with mailer.mail.record_messages() as boite:
        surveillance.surveiller(app,arret=UnCycle())
    assert len(boite)==1
    with app.app_context():
        assert EmailAvertissement.query.one().statut=="envoye"


def test_smtp_accepte_mais_quit_echoue_ne_provoque_pas_de_renvoi(app, monkeypatch):
    from models import EmailAvertissement
    import smtplib
    fermer(app)
    accepted=[]
    class SMTPTest:
        def __init__(self, server, port, timeout=None):
            if timeout is None:
                raise RuntimeError("Délai réseau absent")
        def sendmail(self, sender, recipients, data, *args):
            accepted.append((recipients,data))
            return {}
        def quit(self):
            raise smtplib.SMTPServerDisconnected("déconnexion après DATA")
        def close(self):
            pass
    monkeypatch.setattr(mailer.smtplib,"SMTP",SMTPTest)
    app.config.update(TESTING=False,MAIL_SERVER="smtp.test")
    state=app.extensions["mail"]
    state.suppress=False;state.use_tls=False;state.username=None
    with app.app_context():
        assert mailer.traiter_attente()["envoyes"]==1
        assert mailer.traiter_attente()["envoyes"]==0
        assert EmailAvertissement.query.one().statut=="envoye"
    assert len(accepted)==1


def test_commande_cli_reprend_un_lot(app):
    fermer(app)
    with mailer.mail.record_messages() as boite:
        result=app.test_cli_runner().invoke(args=["envoyer-avertissements"])
    assert result.exit_code==0 and "1 accepté" in result.output
    assert len(boite)==1
