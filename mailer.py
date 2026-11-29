"""US-06 : avertissements persistés, envoyés hors des requêtes puis repris si échec."""
import smtplib
import ssl
import uuid
from time import monotonic
from datetime import timedelta
from flask import current_app
from flask_mail import Mail, Message, Connection
from models import db, EmailAvertissement, maintenant


class ConnexionBornee(Connection):
    """Flask-Mail avec délai réseau par connexion, sans changer le socket global."""
    def configure_host(self):
        timeout = current_app.config['MAIL_TIMEOUT']
        host = None
        try:
            if self.mail.use_ssl:
                host = smtplib.SMTP_SSL(self.mail.server, self.mail.port, timeout=timeout,
                                       context=ssl.create_default_context())
            else:
                host = smtplib.SMTP(self.mail.server, self.mail.port, timeout=timeout)
            if self.mail.use_tls:
                host.starttls(context=ssl.create_default_context())
            if self.mail.username and self.mail.password:
                host.login(self.mail.username, self.mail.password)
            return host
        except Exception:
            if host is not None:
                host.close()
            raise

    def __exit__(self, exc_type, exc_value, tb):
        if self.host is not None:
            try:
                self.host.quit()
            except (OSError, smtplib.SMTPException):
                # DATA accepté : un échec QUIT ne doit pas provoquer de renvoi.
                self.host.close()


class MailAvecDelai(Mail):
    def connect(self):
        return ConnexionBornee(current_app.extensions['mail'])


mail = MailAvecDelai()


def preparer_avertissement(etudiant, enseignant, heures, seuil, seance_id):
    """Ajoute à la transaction métier courante ; aucun commit ni SMTP ici."""
    fmt = lambda x: str(round(x, 1)).replace('.', ',')
    message = EmailAvertissement(
        seance_id=seance_id, etudiant_id=etudiant.id, destinataire=etudiant.email,
        sujet="Attendo : seuil d'absences atteint", message_id=f'<attendo-{uuid.uuid4().hex}@attendo.local>',
        corps=(f'Bonjour {etudiant.prenom},\n\n'
               f"Vous cumulez {fmt(heures)} h d'absence avec {enseignant.prenom} {enseignant.nom}, "
               f"ce qui atteint le maximum fixé par l'enseignant ({fmt(seuil)} h).\n\n"
               "Merci de vous rapprocher de votre enseignant ou de l'administration.\n\n"
               'Attendo – message automatique, merci de ne pas répondre.'))
    db.session.add(message)
    return message


def _eligibles():
    return EmailAvertissement.query.filter(
        EmailAvertissement.statut.in_(('en_attente', 'en_cours')),
        EmailAvertissement.prochaine_tentative <= maintenant())


def reserver(message_id):
    """Un seul worker gagne la réservation. Un bail expiré est récupérable."""
    token = uuid.uuid4().hex
    n = _eligibles().filter_by(id=message_id).update({
        'statut': 'en_cours', 'reservation': token,
        'tentatives': EmailAvertissement.tentatives + 1,
        'prochaine_tentative': maintenant() + timedelta(seconds=120)})
    db.session.commit()
    return token if n == 1 else None


def traiter_attente(limite=20, budget_secondes=None):
    """Lot borné : retourne les acceptations SMTP et les échecs du lot."""
    resultat = dict(envoyes=0, echecs=0)
    debut = monotonic()
    ids = [r.id for r in _eligibles().order_by(EmailAvertissement.id).limit(limite)]
    for identifiant in ids:
        if budget_secondes is not None and monotonic() - debut >= budget_secondes:
            break
        token = reserver(identifiant)
        if token is None:
            continue
        row = db.session.get(EmailAvertissement, identifiant)
        tentative = row.tentatives
        message = Message(subject=row.sujet, recipients=[row.destinataire], body=row.corps)
        message.msgId = row.message_id
        db.session.commit()  # libérer la transaction SQL pendant le réseau
        erreur = None
        try:
            if not current_app.testing:
                if not current_app.config.get('MAIL_SERVER'):
                    raise RuntimeError('Configuration SMTP absente')
                if current_app.extensions['mail'].suppress:
                    raise RuntimeError('Envoi SMTP désactivé')
            mail.send(message)
        except Exception as e:
            # Pas de réponse SMTP brute dans les données ou logs (secrets possibles).
            erreur = type(e).__name__
            current_app.logger.warning('Avertissement %s : échec SMTP (%s), nouvelle tentative planifiée.', identifiant, erreur)
        q = EmailAvertissement.query.filter_by(id=identifiant, statut='en_cours', reservation=token)
        if erreur is None:
            n = q.update({'statut': 'envoye', 'envoye_le': maintenant(), 'reservation': None, 'derniere_erreur': None})
            resultat['envoyes'] += n
        else:
            delai = min(900, 60 * 2 ** min(tentative - 1, 4))
            n = q.update({'statut': 'en_attente', 'reservation': None, 'derniere_erreur': erreur,
                          'prochaine_tentative': maintenant() + timedelta(seconds=delai)})
            resultat['echecs'] += n
        db.session.commit()
    return resultat
