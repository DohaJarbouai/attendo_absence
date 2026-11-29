"""US-04 : défi de pose à usage unique, évalué localement côté serveur.

Ce contrôle de mouvement n'est pas un système anti-spoofing certifié.
Les captures sont traitées en mémoire et ne sont jamais enregistrées.
"""
import base64
import binascii
import io
import math
import secrets
from datetime import timedelta
from pathlib import Path
from threading import Lock

from flask import current_app
from models import db, FaceChallenge, maintenant

_creation = Lock()


class ServiceIndisponible(RuntimeError):
    pass


def nouveau_defi(session_id):
    now = maintenant()
    # Conserver une autorisation encore valide même si son défi de capture a expiré.
    FaceChallenge.query.filter(FaceChallenge.expire_le <= now,
        db.or_(FaceChallenge.autorise_jusqua.is_(None), FaceChallenge.autorise_jusqua <= now)).delete()
    # Supprimer aussi un défi déjà consommé dont l'analyse serait encore en cours.
    FaceChallenge.query.filter_by(session_id=session_id).delete()
    actions = ["face"] + (["gauche", "droite"] if secrets.randbelow(2) else ["droite", "gauche"])
    d = FaceChallenge(jeton=secrets.token_urlsafe(32), session_id=session_id,
        actions=",".join(actions), expire_le=now + timedelta(seconds=60))
    db.session.add(d)
    db.session.commit()
    return dict(defi=d.jeton, actions=actions, expire_dans=60)


def bypass_test():
    return current_app.testing and current_app.config.get("LIVENESS_TEST_BYPASS", False)


def revoquer(session_id):
    FaceChallenge.query.filter_by(session_id=session_id).filter(
        FaceChallenge.autorise_jusqua.is_not(None)).update({"autorise_jusqua": None})
    db.session.commit()


def accorder(jeton, session_id):
    n = FaceChallenge.query.filter_by(jeton=jeton, session_id=session_id, utilise=True).update(
        {"autorise_jusqua": maintenant() + timedelta(seconds=current_app.config["FACE_VALID_SECONDS"])})
    db.session.commit()
    return n == 1


def _autorisation(jeton, session_id):
    return FaceChallenge.query.filter_by(jeton=jeton, session_id=session_id, utilise=True).filter(
        FaceChallenge.autorise_jusqua > maintenant())


def autorise(jeton, session_id):
    return isinstance(jeton, str) and _autorisation(jeton, session_id).first() is not None


def consommer_autorisation(jeton, session_id):
    """À valider dans la même transaction que la présence (pas de commit ici)."""
    return _autorisation(jeton, session_id).update({"autorise_jusqua": None}) == 1


def consommer_defi(jeton, session_id):
    """Une mise à jour conditionnelle empêche deux requêtes de réutiliser le défi."""
    if not isinstance(jeton, str) or not 1 <= len(jeton) <= 64:
        return None
    q = FaceChallenge.query.filter_by(jeton=jeton, session_id=session_id, utilise=False)
    d = q.filter(FaceChallenge.expire_le > maintenant()).first()
    if d is None:
        return None
    actions = d.actions.split(",")
    n = q.filter(FaceChallenge.expire_le > maintenant()).update({"utilise": True})
    db.session.commit()
    return actions if n == 1 else None


def _pose_valide(angle, action):
    if not isinstance(angle, (int, float)) or not math.isfinite(angle):
        return False
    if action == "face":
        return abs(angle) <= 12
    if action == "gauche":
        return -50 <= angle <= -15
    return 15 <= angle <= 50


def valider_poses(angles, actions):
    if (len(angles) != 6 or len(actions) != 3 or actions[0] != "face"
            or set(actions[1:]) != {"gauche", "droite"}):
        return False
    return all(_pose_valide(angle, action)
               for i, action in enumerate(actions) for angle in angles[2*i:2*i+2])


def moteur():
    """Un modèle par application ; son utilisation est sérialisée entre threads."""
    with _creation:
        if "liveness" in current_app.extensions:
            return current_app.extensions["liveness"]
        path = Path(current_app.config["LIVENESS_MODEL"])
        if not path.is_file():
            raise ServiceIndisponible("Modèle de contrôle du vivant absent. Contactez l'administrateur.")
        try:
            import mediapipe as mp
            options = mp.tasks.vision.FaceLandmarkerOptions(
                base_options=mp.tasks.BaseOptions(model_asset_path=str(path)),
                running_mode=mp.tasks.vision.RunningMode.IMAGE,
                num_faces=2, min_face_detection_confidence=0.7,
                min_face_presence_confidence=0.7,
                output_facial_transformation_matrixes=True)
            detector = mp.tasks.vision.FaceLandmarker.create_from_options(options)
        except (ImportError, OSError, RuntimeError, ValueError) as e:
            current_app.logger.error("Initialisation du contrôle du vivant impossible : %s", type(e).__name__)
            raise ServiceIndisponible("Contrôle du vivant indisponible. Contactez l'administrateur.") from e
        current_app.extensions["liveness"] = (mp, detector, Lock())
        return current_app.extensions["liveness"]


def angle_visage(result):
    if len(result.face_landmarks) != 1 or len(result.facial_transformation_matrixes) != 1:
        raise ValueError("Un seul visage doit être visible sur chaque capture.")
    matrix = result.facial_transformation_matrixes[0]
    # Images brutes non retournées : gauche anatomique = nez vers la droite de l'image.
    angle = -math.degrees(math.atan2(float(matrix[0][2]), float(matrix[2][2])))
    if not math.isfinite(angle):
        raise ValueError("Position du visage illisible. Réessayez face à la lumière.")
    return angle


def decoder_images(frames):
    """Décode les captures RGB en mémoire avec des limites de format et de taille."""
    try:
        import numpy as np
        from PIL import Image, UnidentifiedImageError
    except ImportError as e:
        raise ServiceIndisponible("Dépendances du contrôle du vivant absentes.") from e
    images = []
    for frame in frames:
        try:
            raw = base64.b64decode(frame.split(",", 1)[-1], validate=True)
            with Image.open(io.BytesIO(raw)) as image:
                if image.format not in ("JPEG", "PNG") or not (32 <= image.width <= 1280 and 32 <= image.height <= 1280):
                    raise ValueError("Format ou dimensions d'image invalides.")
                images.append(np.array(image.convert("RGB")))
        except (binascii.Error, UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
            raise ValueError("Capture illisible. Réessayez avec la caméra.") from e
    return images


def analyser_angles(frames):
    """Estime les poses à partir des captures décodées côté serveur."""
    images = decoder_images(frames)
    mp, detector, lock = moteur()
    with lock:
        try:
            return [angle_visage(detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=i))) for i in images]
        except (OSError, RuntimeError) as e:
            raise ServiceIndisponible("Contrôle du vivant indisponible. Réessayez.") from e


def verifier(frames, actions):
    angles = analyser_angles(frames)
    if valider_poses(angles, actions):
        return True, None
    indications = {
        "face": "gardez la tête droite face à la caméra",
        "gauche": "tournez légèrement vers votre épaule gauche",
        "droite": "tournez légèrement vers votre épaule droite",
    }
    for i, action in enumerate(actions):
        if action in indications and not all(_pose_valide(angle, action) for angle in angles[2*i:2*i+2]):
            return False, f"Pose {i+1} non validée : {indications[action]}, puis restez immobile pendant la capture."
    return False, "Mouvement non validé. Recommencez la capture guidée."
