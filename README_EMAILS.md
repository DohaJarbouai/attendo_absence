# Avertissements d'absence : envoi et reprise

Cette version conserve le contrôle du mouvement et le consentement explicite.
Elle fiabilise uniquement les avertissements US-06 / US-10 déjà prévus dans le PDF.

## Utilisation

Aucune installation supplémentaire. Conserver votre `.env`, vos clés et votre
base ; ne pas recréer `.env` à partir du modèle. Redémarrer Flask et la
surveillance après mise à jour. Recharger le navigateur avec Ctrl+F5.

Lorsqu'une clôture fait atteindre le seuil d'absence, le message est sauvegardé
dans la base en même temps que les absences. La réponse indique `email_envoye:
false` et `email_statut: en_attente`. L'écran enseignant affiche « email en attente ».
La clôture n'attend jamais le serveur email.

La commande habituelle continue à faire la clôture ET traite désormais les emails :

```powershell
.\Demarrer_Surveillance.cmd
```

Garder ce terminal actif. Le lanceur lit désormais le même `.env` que le serveur
Flask et ne force plus SQLite. À chaque cycle,
la surveillance tente les emails arrivés à échéance : jusqu'à 20, avec un budget
de cinq secondes entre envois (l'envoi déjà commencé peut dépasser ce budget).
Les opérations SMTP ont un délai réseau de 10 secondes. La commande suivante
permet également de tenter un lot, en respectant les dates de réessai :

```powershell
.\.venv\Scripts\python.exe -m flask --app app envoyer-avertissements
```

## Configuration SMTP existante

Remplir les paramètres déjà présents dans votre `.env` avec ceux de votre fournisseur :
`MAIL_SERVER`, `MAIL_PORT`, `MAIL_USE_TLS`, `MAIL_USERNAME`, `MAIL_PASSWORD` et
`MAIL_DEFAULT_SENDER`. Pour SMTP SSL sur le port 465, ajouter `MAIL_USE_SSL=1` et
mettre `MAIL_USE_TLS=0`, si votre fournisseur exige ce mode.

Un `MAIL_SERVER` vide ne supprime plus l'avertissement : il reste en attente.
Après configuration et redémarrage des deux processus, les réessais reprennent.
Pas d'email réel lorsque les tests utilisent la simulation Flask-Mail.

## États et garanties

- `en_attente` : à envoyer, ou échec précédent. Aucun succès n'est déclaré.
- `en_cours` : réservation temporaire par un processus.
- `envoye` : le serveur SMTP a accepté le message ; date stockée dans `envoye_le`.

Échec : nouvelle tentative après 1 min, 2 min, 4 min, 8 min, puis toutes les
15 min. La file survit au redémarrage. Une réservation abandonnée redevient
disponible après deux minutes. Un message déjà envoyé n'est pas repris au cycle
suivant. Son Message-ID reste le même pendant les réessais.

SMTP ne prouve pas la réception dans la boîte de l'étudiant. En cas de crash
juste après l'acceptation SMTP mais avant l'enregistrement du succès en base,
un doublon reste possible au réessai ; le protocole SMTP n'offre pas de garantie
d'envoi exactement une fois. Aucun ancien échec antérieur à cette mise à jour
ne peut être retrouvé automatiquement, car il n'était pas enregistré.

## Base et tests

`db.create_all()` crée uniquement la nouvelle table `email_avertissement` au
redémarrage, sans changer les tables existantes. Si le compte SQL n'a pas ce
droit, faire exécuter uniquement le bloc `CREATE TABLE email_avertissement` de
`schema.sql` par l'administrateur de la base. Ne pas réexécuter le schéma complet.

```powershell
python -m pytest -q
node --test tests/test_faceflow.cjs tests/test_consent.cjs
```

Les essais de panne et de reprise utilisent une base temporaire et un transport
simulé. Aucun email externe réel n'est envoyé lors de cette vérification.

Résultat : 86 tests Python et 5 tests JavaScript réussis. Le lanceur Windows a
également été exécuté en environnement isolé pour vérifier le choix de la base.
