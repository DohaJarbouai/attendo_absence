# Attendo. Lancer : pip install -r requirements.txt && flask --app app run --debug
# Données de démo : flask --app app seed
import os
from datetime import date, time
from flask import Flask, render_template
from sqlalchemy.engine import URL
from werkzeug.security import generate_password_hash
from models import db, Filiere, Enseignant, Administrateur, Utilisateur, Seance
import click
import etudiant, administration

def db_uri():
    """MySQL par défaut (variables DB_*), ou DATABASE_URL complet. Le mot de passe peut contenir des caractères spéciaux."""
    if os.environ.get("DATABASE_URL"): return os.environ["DATABASE_URL"]
    return URL.create(
        "mysql+pymysql",
        username="root",
        password="",
        host="127.0.0.1",
        port=3306,
        database="attendo",
        query={"charset": "utf8mb4"}
    )

def create_app(config=None):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev-change-me"),
        SQLALCHEMY_DATABASE_URI=db_uri(), SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True, "pool_recycle": 280},  # reconnexion si MySQL coupe la connexion
        SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", MAX_CONTENT_LENGTH=2_000_000,
        SEND_FILE_MAX_AGE_DEFAULT=0, TEMPLATES_AUTO_RELOAD=True,
        SESSION_HOURS=2, QR_VALIDITY=10, QR_TOLERANCE=3,
        FACE_THRESHOLD=0.5, FACE_MIN_MOUVEMENT=2.0, FACE_VALID_SECONDS=300, FACE_DEV=True)  # FACE_DEV=False en production
    app.config.update(config or {})
    db.init_app(app); app.register_blueprint(etudiant.bp); app.register_blueprint(administration.bp)
    with app.app_context():
        db.create_all()
        if not Filiere.query.first():
            db.session.add_all([Filiere(code=c, nom=n) for c, n in [("GL1", "Génie logiciel 1"), ("GL2", "Génie logiciel 2"), ("RT1", "Réseaux et télécoms 1")]])
            db.session.commit()

    @app.get("/")
    def index(): return render_template("index.html")
    @app.get("/inscription")
    def register(): return render_template("register.html", filieres=Filiere.query.order_by(Filiere.nom).all())
    @app.get("/enseignant")
    def teacher(): return render_template("teacher.html")   # TODO : backend enseignant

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
        """Crée un enseignant et une séance ouverte pour GL1."""
        ens = Enseignant.query.first() or Enseignant(nom="Benali", prenom="Pr.", email="benali@ecole.ma", mot_de_passe_hash=generate_password_hash("Enseignant123"))
        db.session.add(ens); db.session.flush()
        s = Seance(enseignant_id=ens.id, date=date.today(), heure_debut=time(8, 30), heure_fin=time(10, 30), filieres=[Filiere.query.filter_by(code="GL1").first()])
        db.session.add(s); db.session.commit()
        print(f"Séance démo n°{s.id} créée. Jeton QR de test : /api/dev/qr/{s.id}")
    return app
