"""Correspondance faciale individuelle avec OpenCV YuNet et SFace."""
from pathlib import Path
from threading import Lock

from flask import current_app

from liveness import ServiceIndisponible, decoder_images

_creation = Lock()
_FORMAT = b"SFACE1\0"
_TAILLE = 128


def _moteur():
    with _creation:
        if "face_identity" in current_app.extensions:
            return current_app.extensions["face_identity"]
        try:
            import cv2
            import numpy as np
        except ImportError as e:
            raise ServiceIndisponible("Dépendances de la reconnaissance faciale absentes.") from e
        assets = Path(current_app.root_path) / "assets"
        try:
            detecteur = cv2.FaceDetectorYN.create(
                str(assets / "face_detection_yunet_2026may.onnx"), "", (320, 320), 0.8)
            reconnaissance = cv2.FaceRecognizerSF.create(
                str(assets / "face_recognition_sface_2021dec.onnx"), "")
        except cv2.error as e:
            current_app.logger.error("Initialisation de la reconnaissance faciale impossible.")
            raise ServiceIndisponible("Service de reconnaissance faciale indisponible.") from e
        moteur = (cv2, np, detecteur, reconnaissance, Lock())
        current_app.extensions["face_identity"] = moteur
        return moteur


def _normaliser(np, vecteur):
    norme = np.linalg.norm(vecteur)
    if not np.isfinite(norme) or norme <= 0:
        raise ValueError("Gabarit facial illisible.")
    return vecteur / norme


def _analyser(frames):
    images = decoder_images(frames)
    cv2, np, detecteur, reconnaissance, lock = _moteur()
    encodages = []
    with lock:
        try:
            for rgb in images:
                image = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
                detecteur.setInputSize((image.shape[1], image.shape[0]))
                _, visages = detecteur.detect(image)
                if visages is None or len(visages) != 1:
                    raise ValueError("Un seul visage doit être visible sur chaque capture. Placez-vous face à la lumière.")
                visage = reconnaissance.alignCrop(image, visages[0])
                vecteur = reconnaissance.feature(visage).reshape(_TAILLE)
                encodages.append(_normaliser(np, vecteur).copy())
        except cv2.error as e:
            current_app.logger.error("Analyse de reconnaissance faciale impossible.")
            raise ServiceIndisponible("Service de reconnaissance faciale indisponible.") from e
    return np, np.stack(encodages)


def enroller(frames):
    """Enregistre un gabarit versionné à partir des captures du même visage."""
    if current_app.config["FACE_DEV"]:
        return b"DEV", None
    try:
        np, encodages = _analyser(frames)
        reference = _normaliser(np, encodages.mean(axis=0))
    except ValueError as e:
        return None, str(e)
    if np.min(encodages @ encodages[0]) < current_app.config["FACE_COSINE_THRESHOLD"]:
        return None, "Les captures ne correspondent pas au même visage. Recommencez l’enregistrement."
    return _FORMAT + reference.astype("<f4").tobytes(), None


def erreur_gabarit(ref):
    if ref == b"DEV" and current_app.config["FACE_DEV"]:
        return None
    if not ref.startswith(_FORMAT) or len(ref) != len(_FORMAT) + _TAILLE * 4:
        return "Gabarit incompatible. Demandez à l’administrateur de réinitialiser votre visage."
    return None


def visage_deja_enregistre(gabarit, autres_gabarits):
    """Compare les gabarits réels au même seuil que la vérification du visage."""
    if gabarit == b"DEV":
        return False
    import numpy as np

    reference = _normaliser(np, np.frombuffer(gabarit, dtype="<f4", offset=len(_FORMAT)))
    seuil = current_app.config["FACE_COSINE_THRESHOLD"]
    for autre in autres_gabarits:
        if autre == b"DEV" or erreur_gabarit(autre):
            continue
        try:
            candidat = _normaliser(np, np.frombuffer(autre, dtype="<f4", offset=len(_FORMAT)))
        except ValueError:
            continue
        if reference @ candidat >= seuil:
            return True
    return False


def verifier(frames, ref):
    """Vérifie toutes les captures contre le gabarit du compte connecté."""
    erreur = erreur_gabarit(ref)
    if erreur:
        return False, erreur
    if ref == b"DEV":
        return True, None
    try:
        np, encodages = _analyser(frames)
        reference = _normaliser(np, np.frombuffer(ref, dtype="<f4", offset=len(_FORMAT)))
    except ValueError as e:
        return False, str(e)
    if np.min(encodages @ reference) < current_app.config["FACE_COSINE_THRESHOLD"]:
        return False, "Visage non reconnu."
    return True, None
