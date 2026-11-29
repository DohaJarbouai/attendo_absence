-- Attendo : schéma MySQL 8 (généré depuis models.py)
CREATE DATABASE IF NOT EXISTS attendo CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE attendo;

CREATE TABLE filiere (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	code VARCHAR(10) NOT NULL, 
	nom VARCHAR(80) NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;


CREATE TABLE utilisateur (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	nom VARCHAR(60) NOT NULL, 
	prenom VARCHAR(60) NOT NULL, 
	email VARCHAR(120) NOT NULL, 
	`role` VARCHAR(20) NOT NULL, 
	mot_de_passe_hash VARCHAR(255) NOT NULL, 
	cree_le DATETIME, 
	matricule VARCHAR(30), 
	filiere_id INTEGER, 
	donnees_faciales BLOB, 
	consentement_visage_le DATETIME, 
	max_heures_absence INTEGER, 
	PRIMARY KEY (id), 
	UNIQUE (matricule), 
	FOREIGN KEY(filiere_id) REFERENCES filiere (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE UNIQUE INDEX ix_utilisateur_email ON utilisateur (email);

CREATE TABLE verrou_enregistrement_visage (
    id INTEGER NOT NULL PRIMARY KEY
) ENGINE=InnoDB;

CREATE TABLE seance (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	enseignant_id INTEGER NOT NULL, 
	date DATE NOT NULL, 
	heure_debut TIME NOT NULL, 
	heure_fin TIME NOT NULL, 
	statut VARCHAR(12), 
	PRIMARY KEY (id), 
	FOREIGN KEY(enseignant_id) REFERENCES utilisateur (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE session_active (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	utilisateur_id INTEGER NOT NULL, 
	jeton VARCHAR(64) NOT NULL, 
	debut DATETIME, 
	expire_le DATETIME NOT NULL, 
	active BOOL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(utilisateur_id) REFERENCES utilisateur (id), 
	UNIQUE (jeton)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_session_active_utilisateur_id ON session_active (utilisateur_id);

CREATE TABLE face_challenge (
    id INTEGER NOT NULL AUTO_INCREMENT PRIMARY KEY,
    jeton VARCHAR(64) NOT NULL UNIQUE,
    session_id INTEGER NOT NULL,
    actions VARCHAR(32) NOT NULL,
    expire_le DATETIME NOT NULL,
    utilise BOOL NOT NULL DEFAULT FALSE,
    autorise_jusqua DATETIME,
    FOREIGN KEY (session_id) REFERENCES session_active (id) ON DELETE CASCADE,
    INDEX ix_face_challenge_session_id (session_id),
    INDEX ix_face_challenge_expire_le (expire_le)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE presence (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	etudiant_id INTEGER NOT NULL, 
	seance_id INTEGER NOT NULL, 
	horodatage DATETIME, 
	statut VARCHAR(10), 
	PRIMARY KEY (id), 
	CONSTRAINT uq_une_presence_par_seance UNIQUE (etudiant_id, seance_id), 
	FOREIGN KEY(etudiant_id) REFERENCES utilisateur (id), 
	FOREIGN KEY(seance_id) REFERENCES seance (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE seance_filiere (
	seance_id INTEGER NOT NULL, 
	filiere_id INTEGER NOT NULL, 
	PRIMARY KEY (seance_id, filiere_id), 
	FOREIGN KEY(seance_id) REFERENCES seance (id), 
	FOREIGN KEY(filiere_id) REFERENCES filiere (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE justificatif_absence (
    presence_id INTEGER NOT NULL PRIMARY KEY,
    document MEDIUMBLOB NOT NULL,
    format VARCHAR(4) NOT NULL,
    statut VARCHAR(16) NOT NULL DEFAULT 'en_attente',
    depose_le DATETIME NOT NULL,
    decide_le DATETIME,
    FOREIGN KEY (presence_id) REFERENCES presence (id) ON DELETE CASCADE,
    INDEX ix_justificatif_absence_statut (statut)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- US-06 : file durable d'avertissements. Pour une base existante, créer seulement cette table.
CREATE TABLE email_avertissement (
    id INTEGER NOT NULL AUTO_INCREMENT PRIMARY KEY,
    seance_id INTEGER NOT NULL,
    etudiant_id INTEGER NOT NULL,
    destinataire VARCHAR(120) NOT NULL,
    sujet VARCHAR(160) NOT NULL,
    corps TEXT NOT NULL,
    message_id VARCHAR(100) NOT NULL UNIQUE,
    statut VARCHAR(16) NOT NULL DEFAULT 'en_attente',
    tentatives INTEGER NOT NULL DEFAULT 0,
    prochaine_tentative DATETIME NOT NULL,
    reservation VARCHAR(32),
    derniere_erreur VARCHAR(100),
    cree_le DATETIME NOT NULL,
    envoye_le DATETIME,
    CONSTRAINT uq_avertissement_seance_etudiant UNIQUE (seance_id, etudiant_id),
    FOREIGN KEY (seance_id) REFERENCES seance (id),
    FOREIGN KEY (etudiant_id) REFERENCES utilisateur (id),
    INDEX ix_email_avertissement_statut (statut),
    INDEX ix_email_avertissement_prochaine_tentative (prochaine_tentative)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
