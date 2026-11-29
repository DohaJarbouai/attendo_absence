"""Dépôt privé et décision de l’enseignant sur les justificatifs d’absence."""
import io
from secrets import compare_digest, token_urlsafe

from flask import Blueprint, abort, flash, g, redirect, request, send_file, session, url_for
from PIL import Image
from sqlalchemy.exc import IntegrityError
from werkzeug.exceptions import RequestEntityTooLarge

from models import db, JustificatifAbsence, Presence, Seance, maintenant
from security import enseignant_requis, etudiant_requis

bp = Blueprint("justificatifs", __name__)
TAILLE_MAX = 1_800_000
TYPES = {"pdf": "application/pdf", "jpg": "image/jpeg", "png": "image/png"}
DECISIONS = {"accepte": "Justificatif accepté.", "refuse": "Justificatif refusé."}


def jeton_formulaire():
    if "justificatif_csrf" not in session:
        session["justificatif_csrf"] = token_urlsafe(32)
    return session["justificatif_csrf"]


def _verifier_formulaire():
    attendu = session.get("justificatif_csrf")
    fourni = request.form.get("csrf_token", "").encode("utf-8")
    if not attendu or not compare_digest(attendu.encode("utf-8"), fourni):
        abort(403)


def _format_document(contenu):
    if contenu.startswith(b"%PDF-") and contenu.rstrip().endswith(b"%%EOF"):
        return "pdf"
    try:
        with Image.open(io.BytesIO(contenu), formats=["JPEG", "PNG"]) as image:
            if image.width * image.height > 20_000_000:
                return None
            format_image = image.format
            image.verify()
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        return None
    return {"JPEG": "jpg", "PNG": "png"}.get(format_image)


def _retour_etudiant(message, categorie="justificatif-erreur"):
    flash(message, categorie)
    return redirect(url_for("etudiant.espace", _anchor="attendance-history-title"), code=303)


def _retour_enseignant(message, categorie="justificatif-erreur"):
    flash(message, categorie)
    return redirect(url_for("enseignant.page", _anchor="justificatifs-titre"), code=303)


def _telecharger(justificatif):
    reponse = send_file(
        io.BytesIO(justificatif.document), mimetype=TYPES[justificatif.format],
        as_attachment=True, download_name=f"justificatif-{justificatif.presence_id}.{justificatif.format}",
        conditional=False,
    )
    reponse.headers["Cache-Control"] = "no-store"
    reponse.headers["X-Content-Type-Options"] = "nosniff"
    return reponse


def _justificatif_enseignant(presence_id):
    return (
        JustificatifAbsence.query.join(Presence, JustificatifAbsence.presence_id == Presence.id)
        .join(Seance, Presence.seance_id == Seance.id)
        .filter(JustificatifAbsence.presence_id == presence_id, Seance.enseignant_id == g.enseignant.id)
        .first_or_404()
    )


@bp.post("/etudiant/absences/<int:presence_id>/justificatif")
@etudiant_requis()
def deposer(presence_id):
    absence = Presence.query.filter_by(id=presence_id, etudiant_id=g.etudiant.id, statut="absent").first_or_404()
    try:
        _verifier_formulaire()
        fichier = request.files.get("document")
    except RequestEntityTooLarge:
        return _retour_etudiant("Le document doit faire au maximum 1,8 Mo.")
    if db.session.get(JustificatifAbsence, absence.id):
        return _retour_etudiant("Un justificatif a déjà été déposé pour cette absence.")
    contenu = fichier.read(TAILLE_MAX + 1) if fichier else b""
    if not contenu or len(contenu) > TAILLE_MAX:
        return _retour_etudiant("Sélectionnez un document de 1,8 Mo maximum.")
    format_document = _format_document(contenu)
    if format_document is None:
        return _retour_etudiant("Joignez un document PDF, JPEG ou PNG lisible.")
    db.session.add(JustificatifAbsence(presence_id=absence.id, document=contenu, format=format_document))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        if db.session.get(JustificatifAbsence, absence.id):
            return _retour_etudiant("Un justificatif a déjà été déposé pour cette absence.")
        raise
    return _retour_etudiant("Justificatif transmis à votre enseignant.", "justificatif-ok")


@bp.get("/etudiant/absences/<int:presence_id>/justificatif")
@etudiant_requis()
def document_etudiant(presence_id):
    justificatif = (
        JustificatifAbsence.query.join(Presence, JustificatifAbsence.presence_id == Presence.id)
        .filter(JustificatifAbsence.presence_id == presence_id, Presence.etudiant_id == g.etudiant.id)
        .first_or_404()
    )
    return _telecharger(justificatif)


@bp.get("/enseignant/justificatifs/<int:presence_id>/document")
@enseignant_requis()
def document_enseignant(presence_id):
    return _telecharger(_justificatif_enseignant(presence_id))


@bp.post("/enseignant/justificatifs/<int:presence_id>/decision")
@enseignant_requis()
def decider(presence_id):
    _verifier_formulaire()
    justificatif = _justificatif_enseignant(presence_id)
    decision = request.form.get("decision")
    if decision not in DECISIONS:
        return _retour_enseignant("Choisissez d’accepter ou de refuser le justificatif.")
    nb_modifies = JustificatifAbsence.query.filter_by(
        presence_id=justificatif.presence_id, statut="en_attente"
    ).update({"statut": decision, "decide_le": maintenant()})
    db.session.commit()
    if not nb_modifies:
        return _retour_enseignant("Une décision a déjà été enregistrée pour ce justificatif.")
    return _retour_enseignant(DECISIONS[decision], "justificatif-ok")
