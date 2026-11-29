"""Modèle de données (section 7 du compte rendu). Héritage SQLAlchemy en table unique (colonne `role`)."""
from datetime import datetime, timezone
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import UniqueConstraint
from sqlalchemy.dialects.mysql import MEDIUMBLOB

db = SQLAlchemy()
def maintenant(): return datetime.now(timezone.utc).replace(tzinfo=None)   # UTC naïf

seance_filiere = db.Table("seance_filiere",   # une séance concerne une ou deux filières (EF-04)
    db.Column("seance_id", db.ForeignKey("seance.id"), primary_key=True),
    db.Column("filiere_id", db.ForeignKey("filiere.id"), primary_key=True))

verrou_enregistrement_visage = db.Table("verrou_enregistrement_visage",
    db.Column("id", db.Integer, primary_key=True, autoincrement=False),
    mysql_engine="InnoDB")

class Filiere(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(10), unique=True, nullable=False)
    nom = db.Column(db.String(80), nullable=False)

class Utilisateur(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(60), nullable=False)
    prenom = db.Column(db.String(60), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    role = db.Column(db.String(20), nullable=False)
    mot_de_passe_hash = db.Column(db.String(255), nullable=False)
    cree_le = db.Column(db.DateTime, default=maintenant)
    __mapper_args__ = {"polymorphic_on": role, "polymorphic_identity": "utilisateur"}

class Etudiant(Utilisateur):
    __mapper_args__ = {"polymorphic_identity": "etudiant"}
    matricule = db.Column(db.String(30), unique=True)
    filiere_id = db.Column(db.ForeignKey("filiere.id"))
    filiere = db.relationship("Filiere", backref="etudiants")
    donnees_faciales = db.Column(db.LargeBinary)          # gabarit chiffré (Fernet), jamais de photo
    consentement_visage_le = db.Column(db.DateTime)

class Enseignant(Utilisateur):
    __mapper_args__ = {"polymorphic_identity": "enseignant"}
    max_heures_absence = db.Column(db.Integer, default=6)

class Administrateur(Utilisateur):
    __mapper_args__ = {"polymorphic_identity": "administrateur"}

class SessionActive(db.Model):                           # RG-04 : une seule session active, 2 h
    id = db.Column(db.Integer, primary_key=True)
    utilisateur_id = db.Column(db.ForeignKey("utilisateur.id"), nullable=False, index=True)
    utilisateur = db.relationship("Utilisateur")
    jeton = db.Column(db.String(64), unique=True, nullable=False)
    debut = db.Column(db.DateTime, default=maintenant)
    expire_le = db.Column(db.DateTime, nullable=False)
    active = db.Column(db.Boolean, default=True)

class FaceChallenge(db.Model):
    """Défi US-04 lié à une connexion, sans image ni donnée biométrique."""
    id = db.Column(db.Integer, primary_key=True)
    jeton = db.Column(db.String(64), unique=True, nullable=False)
    session_id = db.Column(db.ForeignKey("session_active.id", ondelete="CASCADE"), nullable=False, index=True)
    actions = db.Column(db.String(32), nullable=False)
    expire_le = db.Column(db.DateTime, nullable=False, index=True)
    utilise = db.Column(db.Boolean, default=False, nullable=False)
    autorise_jusqua = db.Column(db.DateTime)


class Seance(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    enseignant_id = db.Column(db.ForeignKey("utilisateur.id"), nullable=False)
    date = db.Column(db.Date, nullable=False)
    heure_debut = db.Column(db.Time, nullable=False)
    heure_fin = db.Column(db.Time, nullable=False)
    statut = db.Column(db.String(12), default="en_cours")   # en_cours | terminee
    filieres = db.relationship("Filiere", secondary=seance_filiere)

class Presence(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    etudiant_id = db.Column(db.ForeignKey("utilisateur.id"), nullable=False)
    seance_id = db.Column(db.ForeignKey("seance.id"), nullable=False)
    horodatage = db.Column(db.DateTime, default=maintenant)
    statut = db.Column(db.String(10), default="present")    # present | absent
    __table_args__ = (UniqueConstraint("etudiant_id", "seance_id", name="uq_une_presence_par_seance"),)  # RG-02


class JustificatifAbsence(db.Model):
    presence_id = db.Column(db.ForeignKey("presence.id", ondelete="CASCADE"), primary_key=True)
    document = db.deferred(db.Column(db.LargeBinary().with_variant(MEDIUMBLOB(), "mysql", "mariadb"), nullable=False))
    format = db.Column(db.String(4), nullable=False)
    statut = db.Column(db.String(16), nullable=False, default="en_attente", index=True)
    depose_le = db.Column(db.DateTime, nullable=False, default=maintenant)
    decide_le = db.Column(db.DateTime)


class EmailAvertissement(db.Model):
    """US-06 : avertissement durable, enregistré avec les absences."""
    id = db.Column(db.Integer, primary_key=True)
    seance_id = db.Column(db.ForeignKey("seance.id"), nullable=False)
    etudiant_id = db.Column(db.ForeignKey("utilisateur.id"), nullable=False)
    destinataire = db.Column(db.String(120), nullable=False)
    sujet = db.Column(db.String(160), nullable=False)
    corps = db.Column(db.Text, nullable=False)
    message_id = db.Column(db.String(100), nullable=False, unique=True)
    statut = db.Column(db.String(16), nullable=False, default="en_attente", index=True)
    tentatives = db.Column(db.Integer, nullable=False, default=0)
    prochaine_tentative = db.Column(db.DateTime, nullable=False, default=maintenant, index=True)
    reservation = db.Column(db.String(32))
    derniere_erreur = db.Column(db.String(100))
    cree_le = db.Column(db.DateTime, nullable=False, default=maintenant)
    envoye_le = db.Column(db.DateTime)
    __table_args__ = (UniqueConstraint("seance_id", "etudiant_id", name="uq_avertissement_seance_etudiant"),)
