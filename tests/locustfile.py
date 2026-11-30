"""Test de charge : 120 étudiants qui scannent en même temps (exigence non fonctionnelle : 120 scans simultanés, présence en moins de 3 s).

Préparation  : flask --app app seed-charge --n 120        (affiche le numéro de séance)
Serveur      : flask --app app run --debug                (le mode debug expose /api/dev/qr/<id>)
Lancement    : SEANCE_ID=1 locust -f tests/locustfile.py --host http://127.0.0.1:5000 --users 120 --spawn-rate 120 --headless -t 30s
(sous Windows PowerShell : $env:SEANCE_ID=1; locust -f tests/locustfile.py ...)
Pour un vrai test de charge, utiliser un serveur WSGI (waitress) plutôt que le serveur de développement.
LIVENESS_IMAGES_DIR : dossier de captures JPEG de test consenties, nommées
face_1.jpg, face_2.jpg, gauche_1.jpg, gauche_2.jpg, droite_1.jpg, droite_2.jpg.
Le serveur vérifie réellement leurs poses. FACE_DEV=1 reste nécessaire pour
les gabarits factices de seed-charge. Ce scénario mesure le flux technique,
pas l'identification réelle de 120 personnes ni la résistance à une vidéo.
"""
import base64, itertools, os
from pathlib import Path
from locust import HttpUser, task, between
from locust.exception import StopUser

SEANCE = os.environ.get("SEANCE_ID", "1")
N = int(os.environ.get("NB_ETUDIANTS", "120"))
compteur = itertools.count(1)
images_dir = os.environ.get("LIVENESS_IMAGES_DIR")
if not images_dir:
    raise RuntimeError("Définissez LIVENESS_IMAGES_DIR avec les six captures de pose de test ; les images factices sont refusées.")
IMAGES = {a: ["data:image/jpeg;base64," + base64.b64encode((Path(images_dir) / f"{a}_{n}.jpg").read_bytes()).decode()
              for n in (1, 2)] for a in ("face", "gauche", "droite")}

class Etudiant(HttpUser):
    wait_time = between(0.2, 1.0)

    def on_start(self):
        n = (next(compteur) - 1) % N + 1
        r = self.client.post("/connexion", data=dict(role="etudiant", email=f"etu{n:03d}@test.ma", password="Test12345"), name="connexion")
        if r.status_code != 200: raise StopUser()

    @task
    def scanner(self):
        defi = self.client.post("/api/visage/defi", name="defi visage").json()
        if not defi.get("ok"): raise StopUser()
        frames = [image for action in defi["actions"] for image in IMAGES[action]]
        r = self.client.post("/api/visage/verification", json=dict(images=frames, defi=defi["defi"]), name="visage")
        if r.status_code != 200: raise StopUser()
        jeton = self.client.get(f"/api/dev/qr/{SEANCE}", name="qr (dev)").json().get("jeton")
        with self.client.post("/api/presence", json=dict(jeton_qr=jeton), name="presence", catch_response=True) as r:
            if r.status_code in (201, 409): r.success()          # 409 = déjà présent (relance du test)
            else: r.failure(f"{r.status_code} {r.text[:80]}")
        raise StopUser()
