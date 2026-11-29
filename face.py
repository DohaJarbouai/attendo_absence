"""Reconnaissance faciale (EF-02, EF-08). Utilise face_recognition si installé ; sinon mode DEV (FACE_DEV)."""
import base64, io
from flask import current_app
try:
    import numpy as np, face_recognition
    from PIL import Image
    DISPO = True
except ImportError:
    DISPO = False

def _imgs(frames): return [np.array(Image.open(io.BytesIO(base64.b64decode(f.split(",", 1)[-1]))).convert("RGB")) for f in frames]

def _analyser(frames):
    imgs = _imgs(frames)
    encs = [e[0] for e in (face_recognition.face_encodings(i) for i in imgs) if len(e) == 1]  # un seul visage par image
    return encs

def enroller(frames):
    """Retourne (gabarit_en_clair, erreur). Les photos ne sont jamais conservées."""
    if not DISPO:
        return (b"DEV", None) if current_app.config["FACE_DEV"] else (None, "Service de reconnaissance indisponible.")
    encs = _analyser(frames)
    if len(encs) < 3: return None, "Visage non détecté de façon fiable. Placez-vous face à la lumière, seul(e) dans le cadre."
    return np.mean(encs, axis=0).astype("float64").tobytes(), None

def verifier(frames, ref):
    """Correspondance d'identité. Le vivant est vérifié séparément dans l'API."""
    if ref == b"DEV": return (True, None) if current_app.config["FACE_DEV"] else (False, "Gabarit de démonstration refusé.")
    if not DISPO: return False, "Service de reconnaissance indisponible."
    encs = _analyser(frames)
    if len(encs) != len(frames): return False, "Un seul visage doit être reconnu sur chaque capture. Placez-vous face à la lumière."
    d = np.linalg.norm(np.array(encs) - np.frombuffer(ref, dtype="float64"), axis=1)
    return (True, None) if float(np.max(d)) <= current_app.config["FACE_THRESHOLD"] else (False, "Visage non reconnu.")
