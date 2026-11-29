# Contrôle du vivant avant le scan QR

## Consentement explicite à l'inscription (US-02)

Le backend accepte uniquement le booléen JSON `consentement: true` avant de
traiter ou enregistrer le visage. L'absence de réponse, `false`, `null`, les
chaînes de caractères et les nombres sont refusés avec une réponse 422.
Le formulaire envoie ce booléen lorsque la case est cochée et vérifie à nouveau
la case lors de la soumission, même après la capture du visage. La date du
consentement est enregistrée lors de la création du compte.

Cette correction ne nécessite aucune dépendance ni modification de base
supplémentaire. Après mise à jour, redémarrer Flask et recharger la page avec
Ctrl+F5. Conserver les fichiers `.env`, `.face_key` et la base de données existants.

Modification limitée à EF-08 / US-04 du PDF. L'historique et les statistiques
de l'enseignant sont conservés, suivant la décision prise avec le propriétaire.

## Installation

Testé sous Windows avec Python 3.14.6 et MediaPipe 1.2.3, sur CPU.
Dans votre environnement Python du projet :

```powershell
python -m pip install -r requirements.txt
```

MediaPipe installe automatiquement ses dépendances. Les images et la
comparaison des gabarits sont traitées localement par le serveur Attendo.
Les modèles MediaPipe, YuNet et SFace sont fournis dans `assets/`. Le premier
chargement peut être plus lent que les suivants. La correspondance réelle est
active par défaut (`FACE_DEV=0`). Si votre `.env` contient `FACE_DEV=1`, modifiez
cette valeur et redémarrez Flask pour utiliser la correspondance réelle.

Pour intégrer à votre projet existant, conservez votre `.env`, votre base de
données et votre clé `.face_key` / `FACE_KEY`. Le ZIP livré ne contient ni base
étudiante ni clé privée. Ne remplacez pas une clé de chiffrement déjà utilisée :
les anciens gabarits deviendraient illisibles.

Les gabarits de démonstration et les anciens gabarits dlib doivent être remplacés
par un nouvel enregistrement. Dans l’espace administrateur, utilisez « Réinit.
visage » pour le compte concerné. L’étudiant se reconnecte, donne son consentement
et enregistre son visage. L’historique de présence reste associé à son compte.

Redémarrez Flask normalement après installation. `db.create_all()` crée la
nouvelle table `face_challenge`, sans modifier les tables existantes. Le compte
SQL doit pouvoir créer cette table ; sinon faire exécuter uniquement son bloc
`CREATE TABLE` de `schema.sql` par l'administrateur de la base. Ne réexécutez
pas le schéma complet sur une base existante.

La caméra du navigateur nécessite HTTPS, sauf sur localhost. Pour essayer
sur téléphone, utiliser une adresse HTTPS et autoriser la caméra.

## Utilisation

1. Se connecter comme étudiant et cliquer sur « Commencer ».
2. Regarder la caméra, tête droite ; garder le téléphone immobile.
3. Tourner doucement vers l'épaule indiquée, puis maintenir la position.
4. Faire de même dans l'autre sens. L'ordre gauche/droite varie.
5. Le serveur valide les mouvements puis compare les captures au gabarit SFace
   chiffré du compte connecté.
   Le scan s'ouvre uniquement après succès. En cas d'échec, relancer la vérification.

Trois poses, deux images par pose, six images au total. Les images ne sont
jamais écrites sur disque et ne sont pas stockées dans la table des défis.
Les seuils initiaux sont : face dans +/-12 degrés ; rotations entre 15 et
50 degrés. La caméra est libérée même lorsqu'une capture échoue.

## API et sécurité

- `POST /api/visage/defi` (étudiant connecté) : renvoie `defi`, `actions`,
  `expire_dans=60`. Remplace l'ancien défi et efface l'ancienne autorisation.
- `POST /api/visage/verification` : JSON `{"defi":"...","images":[...]}`.
  Le serveur consomme le défi atomiquement avant l'analyse ; il est lié à la
  connexion et expire après 60 secondes. Un échec impose un nouveau défi.
- Les angles sont calculés côté serveur, jamais acceptés du navigateur.
- L'autorisation obtenue est conservée en base et consommée dans la transaction
  de présence. Restaurer un ancien cookie ne permet pas de la réactiver après
  un nouveau défi ou une présence enregistrée.
- Une image illisible ou sans visage, plusieurs visages, une pose immobile,
  inversée ou insuffisante, un défi périmé ou rejoué bloquent la validation.
- Un modèle indisponible renvoie 503 et n'autorise pas le scan.
- Le mode `FACE_DEV=1` autorise les gabarits d’identité factices et conserve
  le contrôle des poses. Réservez-le aux bases de démonstration. Avec `FACE_DEV=0`,
  l’identité est vérifiée localement avec YuNet et SFace. Le seuil de similarité
  cosinus initial est `0.363`, à valider avec les caméras et l’éclairage du projet.
- `LIVENESS_TEST_BYPASS=True` est réservé aux tests historiques utilisant des
  images factices, et ne produit aucun contournement lorsque `TESTING=False`.

Ce contrôle de pose est adapté à une démonstration pédagogique, pas à une
certification anti-spoofing. Une vidéo préparée ou une photo inclinée peut
tromper un estimateur de pose. Le refus d'un portrait immobile ou simplement
déplacé a été vérifié ; les essais humains sur webcam et téléphone (y compris
le sens gauche/droite, la lumière et les lunettes) restent à faire avant usage.

## Vérification

```powershell
python -m pytest -q
node --test tests/test_faceflow.cjs tests/test_consent.cjs
```

Node est uniquement nécessaire pour les tests JavaScript, pas pour lancer
l'application. Les tests Python incluent le vrai moteur sur une image sans
visage. Les tests de politique utilisent des angles contrôlés pour couvrir
les deux ordres, les positions statiques, le rejeu, l'expiration et les erreurs.
Ils ne remplacent pas une validation humaine du mouvement.

Les tests vérifient aussi qu’un ancien gabarit de démonstration est refusé
en mode réel et ne déverrouille pas le scan.

Cette version inclut aussi la reprise durable des avertissements email ; voir
`README_EMAILS.md` pour le fonctionnement de la surveillance et la configuration SMTP.

Le scénario Locust doit désormais fournir de vraies captures de test de poses
via `LIVENESS_IMAGES_DIR` (voir `tests/locustfile.py`). Les anciennes images
factices ne peuvent plus franchir le contrôle actif.

## Modèle tiers

MediaPipe Face Landmarker, modèle officiel Google :
https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task

Documentation : https://developers.google.com/edge/mediapipe/solutions/vision/face_landmarker

Le modèle estime la géométrie faciale ; la logique de défi et d'autorisation
est implémentée dans `liveness.py` et `etudiant.py`.
