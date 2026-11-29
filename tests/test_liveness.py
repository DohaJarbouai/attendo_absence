"""US-04 : le scan reste bloqué sans un défi serveur réussi et non rejoué."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from datetime import timedelta
from types import SimpleNamespace
import pytest
from cryptography.fernet import Fernet
from werkzeug.security import generate_password_hash
from app import create_app
from models import db, Etudiant, Filiere, maintenant

FRAMES = ["data:image/jpeg;base64,AAAA"] * 6


@pytest.fixture
def app():
    a = create_app(dict(TESTING=True, SQLALCHEMY_DATABASE_URI="sqlite://",
                        FACE_KEY=Fernet.generate_key(), SECRET_KEY="test-live", FACE_DEV=True))
    with a.app_context():
        db.session.add(Etudiant(prenom="Test", nom="Vivant", email="live@test.ma",
            matricule="LIVE-01", filiere=Filiere.query.first(),
            mot_de_passe_hash=generate_password_hash("Test12345"),
            donnees_faciales=Fernet(a.config["FACE_KEY"]).encrypt(b"DEV")))
        db.session.commit()
    yield a
    engine = a.extensions.pop("liveness", None)
    if engine:
        engine[1].close()


@pytest.fixture
def client(app):
    c = app.test_client()
    c.post("/connexion", data=dict(email="live@test.ma", password="Test12345"))
    return c


def challenge(client):
    r = client.post("/api/visage/defi")
    assert r.status_code == 201
    return r.json


def test_demo_identity_cannot_bypass_liveness(client):
    r = client.post("/api/visage/verification", json=dict(images=FRAMES))
    assert r.status_code == 403
    with client.session_transaction() as s:
        assert "visage_ok" not in s


def test_challenge_is_authenticated(app):
    assert app.test_client().post("/api/visage/defi").status_code == 401


def test_success_consumes_challenge_and_replay_revokes_authorization(client, monkeypatch):
    import liveness
    d = challenge(client)
    assert d["actions"][0] == "face"
    assert set(d["actions"][1:]) == {"gauche", "droite"}
    def angles(_):
        values = {"face": 0, "gauche": -22, "droite": 22}
        return [values[action] for action in d["actions"] for _ in range(2)]
    monkeypatch.setattr(liveness, "analyser_angles", angles)
    payload = dict(images=FRAMES, defi=d["defi"])
    assert client.post("/api/visage/verification", json=payload).status_code == 200
    with client.session_transaction() as s:
        assert s["visage_ok"] > 0
    assert client.post("/api/visage/verification", json=payload).status_code == 403
    with client.session_transaction() as s:
        assert "visage_ok" not in s


def test_expired_challenge_is_refused(app, client):
    from models import FaceChallenge
    d = challenge(client)
    with app.app_context():
        FaceChallenge.query.one().expire_le = maintenant() - timedelta(seconds=1)
        db.session.commit()
    assert client.post("/api/visage/verification", json=dict(images=FRAMES, defi=d["defi"])).status_code == 403


def test_challenge_cannot_move_to_another_login(app, client):
    d = challenge(client)
    other = app.test_client()
    other.post("/connexion", data=dict(email="live@test.ma", password="Test12345"))
    assert other.post("/api/visage/verification", json=dict(images=FRAMES, defi=d["defi"])).status_code == 403


def test_new_challenge_invalidates_old_one_and_previous_face_success(client):
    old = challenge(client)
    with client.session_transaction() as s:
        s["visage_ok"] = 9999999999
    challenge(client)
    with client.session_transaction() as s:
        assert "visage_ok" not in s
    assert client.post("/api/visage/verification", json=dict(images=FRAMES, defi=old["defi"])).status_code == 403


def test_invalid_payload_revokes_previous_face_success(client):
    with client.session_transaction() as s:
        s["visage_ok"] = 9999999999
    assert client.post("/api/visage/verification", json=dict(images=[])).status_code == 422
    with client.session_transaction() as s:
        assert "visage_ok" not in s


@pytest.mark.parametrize("angles", [
    [0, 0, 0, 0, 0, 0],                 # photo immobile ou simplement déplacée
    [0, 0, 22, 22, -22, -22],           # ordre incorrect
    [0, 0, -22, 0, 22, 22],            # une seule capture respecte la pose
    [20, 20, -22, -22, 22, 22],         # pas de départ face caméra
    [0, 0, -70, -70, 22, 22],           # rotation trop forte pour identifier
    [0, 0, float("nan"), -22, 22, 22],
])
def test_poses_refuse_static_wrong_or_unreliable_sequence(angles):
    import liveness
    assert not liveness.valider_poses(angles, ["face", "gauche", "droite"])


def test_valid_pose_sequence():
    import liveness
    assert liveness.valider_poses([1, -2, -20, -24, 20, 24], ["face", "gauche", "droite"])
    assert liveness.valider_poses([1, -2, 20, 24, -20, -24], ["face", "droite", "gauche"])


def test_invalid_image_is_refused_by_real_decoder(app):
    import liveness
    with app.app_context(), pytest.raises(ValueError):
        liveness.analyser_angles(FRAMES)


def test_multiple_faces_are_rejected():
    import liveness
    with pytest.raises(ValueError):
        liveness.angle_visage(SimpleNamespace(face_landmarks=[[], []], facial_transformation_matrixes=[]))


def test_missing_model_is_refused(app, tmp_path):
    import liveness
    app.config["LIVENESS_MODEL"] = str(tmp_path / "absent.task")
    with app.app_context(), pytest.raises(liveness.ServiceIndisponible):
        liveness.moteur()


def test_failed_movement_consumes_challenge_and_blocks_scan(client, monkeypatch):
    import liveness
    monkeypatch.setattr(liveness, "analyser_angles", lambda _: [0]*6)
    d = challenge(client)
    data = dict(images=FRAMES, defi=d["defi"])
    assert client.post("/api/visage/verification", json=data).status_code == 403
    assert client.post("/api/presence", json={}).json["code"] == "visage_requis"
    # Même après amélioration des captures, l'ancien défi ne peut plus servir.
    values = {"face": 0, "gauche": -22, "droite": 22}
    monkeypatch.setattr(liveness, "analyser_angles", lambda _: [values[a] for a in d["actions"] for _ in range(2)])
    assert client.post("/api/visage/verification", json=data).status_code == 403


def test_service_failure_returns_503_without_authorizing_scan(app, client, monkeypatch):
    import liveness
    def unavailable(_):
        raise liveness.ServiceIndisponible("Service indisponible")
    monkeypatch.setattr(liveness, "analyser_angles", unavailable)
    d = challenge(client)
    assert client.post("/api/visage/verification", json=dict(images=FRAMES, defi=d["defi"])).status_code == 503
    assert client.post("/api/presence", json={}).json["code"] == "visage_requis"


def test_test_bypass_is_ignored_outside_testing(app, client):
    app.config.update(TESTING=False, LIVENESS_TEST_BYPASS=True)
    assert client.post("/api/visage/verification", json=dict(images=FRAMES)).status_code == 403


def test_angle_sign_from_camera_matrix():
    import math
    import liveness
    c, s = math.cos(math.radians(22)), math.sin(math.radians(22))
    matrix = [[c, 0, s, 0], [0, 1, 0, 0], [-s, 0, c, 0], [0, 0, 0, 1]]
    result = SimpleNamespace(face_landmarks=[[]], facial_transformation_matrixes=[matrix])
    assert liveness.angle_visage(result) == pytest.approx(-22)


def test_real_model_refuses_an_image_without_face(app):
    import base64
    import io
    from PIL import Image
    import liveness
    out = io.BytesIO()
    Image.new("RGB", (320, 240), "white").save(out, format="JPEG")
    frame = base64.b64encode(out.getvalue()).decode()
    with app.app_context(), pytest.raises(ValueError, match="Un seul visage"):
        liveness.analyser_angles([frame]*6)


def test_non_object_payload_is_refused(client):
    assert client.post("/api/visage/verification", json=["invalid"]).status_code == 422


def validate_face(client, monkeypatch):
    import liveness
    d = challenge(client)
    values = {"face": 0, "gauche": -22, "droite": 22}
    monkeypatch.setattr(liveness, "analyser_angles", lambda _: [values[a] for a in d["actions"] for _ in range(2)])
    assert client.post("/api/visage/verification", json=dict(images=FRAMES, defi=d["defi"])).status_code == 200
    return client.get_cookie("session").value


def test_old_cookie_cannot_restore_authorization_after_new_challenge(client, monkeypatch):
    old_cookie = validate_face(client, monkeypatch)
    challenge(client)
    client.set_cookie("session", old_cookie)
    r = client.post("/api/presence", json={"jeton_qr": "invalide"})
    assert r.status_code == 403 and r.json["code"] == "visage_requis"


def test_old_cookie_cannot_restore_authorization_after_successful_scan(app, client, monkeypatch):
    from datetime import date, time
    from models import Enseignant, Seance
    from security import emettre_jeton
    with app.app_context():
        ens = Enseignant(prenom="Prof", nom="Test", email="prof@test.ma", mot_de_passe_hash="unused")
        db.session.add(ens)
        db.session.flush()
        s = Seance(enseignant_id=ens.id, date=date.today(), heure_debut=time(8), heure_fin=time(10), filieres=[Filiere.query.first()])
        db.session.add(s)
        db.session.commit()
        qr = emettre_jeton(s.id)
    old_cookie = validate_face(client, monkeypatch)
    assert client.post("/api/presence", json={"jeton_qr": qr}).status_code == 201
    client.set_cookie("session", old_cookie)
    r = client.post("/api/presence", json={"jeton_qr": qr})
    assert r.status_code == 403 and r.json["code"] == "visage_requis"


def test_new_challenge_cancels_an_in_progress_verification(app, client, monkeypatch):
    import liveness
    d = challenge(client)
    other_tab = app.test_client()
    other_tab.set_cookie("session", client.get_cookie("session").value)
    values = {"face": 0, "gauche": -22, "droite": 22}
    def analyse(_):
        challenge(other_tab)
        return [values[a] for a in d["actions"] for _ in range(2)]
    monkeypatch.setattr(liveness, "analyser_angles", analyse)
    assert client.post("/api/visage/verification", json=dict(images=FRAMES, defi=d["defi"])).status_code == 403
