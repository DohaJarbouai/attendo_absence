"""Email d'avertissement (US06) : envoyé à l'étudiant qui atteint le nombre maximal d'heures d'absence fixé par l'enseignant."""
import threading
from flask import current_app
from flask_mail import Mail, Message

mail = Mail()


def _envoyer(app, msg):
    with app.app_context():
        try:
            mail.send(msg)
        except Exception:   # un SMTP en panne ne doit jamais bloquer la clôture de la séance
            app.logger.exception("Email d'avertissement non envoyé à %s", msg.recipients)


def avertir_etudiant(etudiant, enseignant, heures, seuil):
    """Retourne True si l'email a été expédié (ou mis en file), False sinon."""
    app = current_app._get_current_object()
    if not app.testing and not app.config.get("MAIL_SERVER"):
        app.logger.warning("MAIL_SERVER non configuré : email d'avertissement non envoyé à %s.", etudiant.email)
        return False
    fmt = lambda x: str(round(x, 1)).replace(".", ",")
    msg = Message(
        subject="Attendo : seuil d'absences atteint",
        sender=app.config.get("MAIL_DEFAULT_SENDER") or "attendo@localhost",
        recipients=[etudiant.email],
        body=(f"Bonjour {etudiant.prenom},\n\n"
              f"Vous cumulez {fmt(heures)} h d'absence avec {enseignant.prenom} {enseignant.nom}, "
              f"ce qui atteint le maximum fixé par l'enseignant ({fmt(seuil)} h).\n\n"
              "Merci de vous rapprocher de votre enseignant ou de l'administration.\n\n"
              "Attendo – message automatique, merci de ne pas répondre."))
    if app.testing or not app.config.get("MAIL_ASYNC", True):
        _envoyer(app, msg)
    else:
        threading.Thread(target=_envoyer, args=(app, msg), daemon=True).start()   # SMTP lent : ne pas faire attendre l'enseignant
    return True