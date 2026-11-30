# Attendo. Lancer : pip install -r requirements.txt && flask --app app run --debug
# Données de démo : flask --app app seed
import os
import ssl
from datetime import date, time
from flask import Flask, redirect, render_template, url_for
from cryptography.fernet import Fernet
from sqlalchemy import text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.security import generate_password_hash
from models import db, Filiere, Enseignant, Administrateur, Etudiant, Utilisateur, Seance
from filieres import CATALOGUE, FILIERE_DEMO, synchroniser_catalogue
from mailer import mail
from security import fernet
import services
import click
import etudiant, administration, enseignant, justificatifs

def db_uri():
    """DATABASE_URL complet, sinon MySQL avec les variables DB_* du fichier .env (le mot de passe peut contenir des caractères spéciaux)."""
    if os.environ.get("DATABASE_URL"): return os.environ["DATABASE_URL"]
    return URL.create(
        "mysql+pymysql",
        username=os.environ.get("DB_USER", "root"),
        password=os.environ.get("DB_PASSWORD", ""),
        host=os.environ.get("DB_HOST", "127.0.0.1"),
        port=int(os.environ.get("DB_PORT", 3306)),
        database=os.environ.get("DB_NAME", "attendo"),
        query={"charset": "utf8mb4"}
    )

def create_app(config=None):
    sur_render = os.environ.get("RENDER") == "true"
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev-change-me"),
        SQLALCHEMY_DATABASE_URI=db_uri(), SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True, "pool_recycle": 280},
        SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", MAX_CONTENT_LENGTH=2_000_000,
        SESSION_COOKIE_SECURE=sur_render,
        SEND_FILE_MAX_AGE_DEFAULT=0, TEMPLATES_AUTO_RELOAD=True,
        SESSION_HOURS=2, SESSION_HOURS_STAFF=8, QR_VALIDITY=10, QR_TOLERANCE=3,
        FACE_COSINE_THRESHOLD=0.363, FACE_VALID_SECONDS=300,
        FACE_DEV=os.environ.get("FACE_DEV", "0") == "1",
        LIVENESS_MODEL=os.environ.get("LIVENESS_MODEL", os.path.join(app.root_path, "assets", "face_landmarker.task")),
        LIVENESS_TEST_BYPASS=False,  # ignoré hors TESTING ; FACE_DEV ne contourne pas le vivant
        # Emails d'avertissement (US06) : Flask-Mail
        MAIL_SERVER=os.environ.get("MAIL_SERVER", ""), MAIL_PORT=int(os.environ.get("MAIL_PORT", 587)),
        MAIL_USE_TLS=os.environ.get("MAIL_USE_TLS", "1") == "1", MAIL_USERNAME=os.environ.get("MAIL_USERNAME"),
        MAIL_PASSWORD=os.environ.get("MAIL_PASSWORD"),
        MAIL_USE_SSL=os.environ.get("MAIL_USE_SSL", "0") == "1", MAIL_TIMEOUT=10,
        MAIL_DEFAULT_SENDER=os.environ.get("MAIL_DEFAULT_SENDER", "attendo@localhost"),
        # EF-10 : clôture automatique à l'heure de fin (désactivée en tests, car les séances de test ont des heures fixes)
        AUTO_CLOTURE=not (config or {}).get("TESTING", False))
    app.config.update(config or {})
    if os.environ.get("DB_SSL") == "1" and make_url(app.config["SQLALCHEMY_DATABASE_URI"]).drivername == "mysql+pymysql":
        contexte_tls = ssl.create_default_context(cafile=os.environ.get("DB_SSL_CA") or None)
        app.config["SQLALCHEMY_ENGINE_OPTIONS"].setdefault("connect_args", {}).update(
            ssl=contexte_tls, connect_timeout=5)
    if sur_render:
        if len(app.config["SECRET_KEY"]) < 32 or app.config["FACE_DEV"]:
            raise RuntimeError("Render exige un SECRET_KEY d’au moins 32 caractères et FACE_DEV=0.")
        try:
            Fernet(app.config.get("FACE_KEY") or os.environ.get("FACE_KEY", ""))
        except (TypeError, ValueError) as e:
            raise RuntimeError("Configurez une clé Fernet FACE_KEY persistante sur Render.") from e
    if not (app.debug or app.testing):
        if app.config["SECRET_KEY"] == "dev-change-me": app.logger.warning("SECRET_KEY par défaut : définissez-la dans .env.")
        if app.config["FACE_DEV"]: app.logger.warning("FACE_DEV actif : la reconnaissance faciale peut être contournée. Mettre FACE_DEV=0 en production.")
    db.init_app(app); mail.init_app(app)
    app.register_blueprint(etudiant.bp); app.register_blueprint(administration.bp); app.register_blueprint(enseignant.bp)
    app.register_blueprint(justificatifs.bp)
    with app.app_context():
        db.create_all()
        if not Filiere.query.first():
            synchroniser_catalogue()

    @app.get("/")
    def index(): return render_template("index.html")

    @app.get("/healthz")
    def healthz():
        try:
            db.session.execute(text("SELECT 1"))
        except SQLAlchemyError:
            return {"status": "unavailable"}, 503
        return {"status": "ok"}
    @app.get("/inscription")
    def register(): return render_template("register.html", filieres=Filiere.query.order_by(Filiere.nom).all())

    @app.get("/Inscription")
    def register_redirect(): return redirect(url_for("register"), code=308)

    @app.cli.command("synchroniser-filieres")
    def synchroniser_filieres():
        """Installe le nouveau catalogue dans une base Attendo existante."""
        synchroniser_catalogue()
        click.echo(f"Catalogue synchronisé : {len(CATALOGUE)} filières de référence.")

    @app.cli.command("create-admin")
    @click.option("--email", prompt=True)
    @click.option("--prenom", prompt=True)
    @click.option("--nom", prompt=True)
    @click.password_option(help="8 caractères minimum.")
    def create_admin(email, prenom, nom, password):
        """Crée un compte administrateur : flask --app app create-admin"""
        email = email.strip().lower()
        if len(password) < 8: raise click.ClickException("Mot de passe : 8 caractères minimum.")
        if Utilisateur.query.filter_by(email=email).first(): raise click.ClickException("Un compte existe déjà avec cet email.")
        db.session.add(Administrateur(prenom=prenom.strip(), nom=nom.strip(), email=email, mot_de_passe_hash=generate_password_hash(password)))
        db.session.commit(); print(f"Administrateur {email} créé.")

    @app.cli.command("seed")
    def seed():
        """Crée un enseignant et une séance ouverte pour Ingénierie logicielle 1."""
        filiere = Filiere.query.filter_by(code=FILIERE_DEMO).first()
        if not filiere:
            raise click.ClickException("Filière IL1 absente. Lancez synchroniser-filieres.")
        ens = Enseignant.query.first() or Enseignant(nom="Benali", prenom="Pr.", email="benali@ecole.ma", mot_de_passe_hash=generate_password_hash("Enseignant123"))
        db.session.add(ens); db.session.flush()
        s = Seance(enseignant_id=ens.id, date=date.today(), heure_debut=time(8, 30), heure_fin=time(10, 30), filieres=[filiere])
        db.session.add(s); db.session.commit()
        print(f"Séance démo n°{s.id} créée. Jeton QR de test : /api/dev/qr/{s.id}")

    @app.cli.command("cloturer-seances")
    def cloturer_seances():
        """EF-10 : clôture les séances dont l'heure de fin est passée.
        À planifier toutes les 5 minutes (Planificateur de tâches Windows ou cron) : flask --app app cloturer-seances"""
        print(f"{services.cloturer_expirees()} séance(s) clôturée(s).")

    @app.cli.command("surveiller-seances")
    @click.option("--intervalle", default=15, show_default=True,
                  type=click.IntRange(1, 3600), help="Secondes entre deux vérifications.")
    def surveiller_seances(intervalle):
        """Clôture les séances et reprend les emails en attente, sans visite du site."""
        from surveillance import surveiller
        if not app.config.get("AUTO_CLOTURE"):
            raise click.ClickException("La clôture automatique est désactivée.")
        click.echo(f"Surveillance active : vérification toutes les {intervalle} secondes. Ctrl+C pour arrêter.")
        try:
            surveiller(app, intervalle)
        except KeyboardInterrupt:
            click.echo("\nSurveillance arrêtée.")

    @app.cli.command("envoyer-avertissements")
    def envoyer_avertissements():
        """Tente un lot d'emails en attente (la surveillance le fait aussi automatiquement)."""
        import mailer
        resultat = mailer.traiter_attente()
        click.echo(f"{resultat['envoyes']} accepté(s) par SMTP ; {resultat['echecs']} échec(s), conservé(s) pour réessai.")

    @app.cli.command("seed-charge")
    @click.option("--n", default=120, show_default=True, help="Nombre d'étudiants à créer.")
    def seed_charge(n):
        """Prépare le test de charge (tests/locustfile.py) : N étudiants IL1 (etu001@test.ma / Test12345) et une séance ouverte toute la journée.
        Nécessite FACE_DEV=1 (gabarit factice) : à ne JAMAIS lancer sur une base de production."""
        if not app.config["FACE_DEV"]:
            raise click.ClickException("Les comptes de charge nécessitent FACE_DEV=1 dans une base de démonstration.")
        filiere = Filiere.query.filter_by(code=FILIERE_DEMO).first()
        if not filiere:
            raise click.ClickException("Filière IL1 absente. Lancez synchroniser-filieres.")
        h = generate_password_hash("Test12345")
        for i in range(1, n + 1):
            email = f"etu{i:03d}@test.ma"
            if Etudiant.query.filter_by(email=email).first(): continue
            db.session.add(Etudiant(prenom=f"Etu{i:03d}", nom="Charge", email=email, matricule=f"TEST-{i:03d}", filiere=filiere,
                                    mot_de_passe_hash=h, donnees_faciales=fernet().encrypt(b"DEV")))
        ens = Enseignant.query.first() or Enseignant(nom="Benali", prenom="Pr.", email="benali@ecole.ma", mot_de_passe_hash=generate_password_hash("Enseignant123"))
        db.session.add(ens); db.session.flush()
        s = Seance(enseignant_id=ens.id, date=date.today(), heure_debut=time(0, 0), heure_fin=time(23, 59), filieres=[filiere])
        db.session.add(s); db.session.commit()
        print(f"{n} étudiants prêts. Séance n°{s.id}. Lancer : SEANCE_ID={s.id} locust -f tests/locustfile.py --host http://127.0.0.1:5000 (serveur lancé avec --debug)")
    return app
