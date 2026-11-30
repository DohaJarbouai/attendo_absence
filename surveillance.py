"""Surveillance des fins de séance, indépendante des requêtes HTTP."""
from threading import Event
from models import db
import services, mailer


def surveiller(app, intervalle=15, arret=None):
    if intervalle <= 0:
        raise ValueError("L'intervalle doit être strictement positif.")
    if arret is None:
        arret = Event()
    try:
        while not arret.is_set():
            # Un contexte neuf libère la connexion entre deux vérifications.
            with app.app_context():
                try:
                    nombre = services.cloturer_expirees()
                    if nombre:
                        app.logger.info("%s séance(s) clôturée(s).", nombre)
                except Exception:
                    db.session.rollback()
                    app.logger.exception("Échec de la clôture automatique ; nouvelle tentative au prochain cycle.")
                try:
                    resultat = mailer.traiter_attente(budget_secondes=5)
                    if resultat["envoyes"]:
                        app.logger.info("%s avertissement(s) accepté(s) par SMTP.", resultat["envoyes"])
                except Exception:
                    db.session.rollback()
                    app.logger.exception("Traitement des emails interrompu ; reprise au prochain cycle.")
            arret.wait(intervalle)
    finally:
        arret.set()
