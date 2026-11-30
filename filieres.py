"""Catalogue initial des filières et mise à niveau des anciens groupes."""
from models import db, Etudiant, Filiere, seance_filiere

PROGRAMMES = {
    "MGSI": "Management et gouvernance des systèmes d’information",
    "SITCN": "Sécurité IT et confiance numérique",
    "SDBDIA": "SDBDIA",
    "IL": "Ingénierie logicielle",
    "DEIS": "DEIS",
}
ANNEES = ("1re année", "2e année", "3e année")
CATALOGUE = {
    f"{code}{annee}": f"{nom} — {libelle}"
    for code, nom in PROGRAMMES.items()
    for annee, libelle in enumerate(ANNEES, start=1)
}
CATALOGUE["CP1"] = "Cycle préparatoire — 1re année"
FILIERE_DEMO = "IL1"


def synchroniser_catalogue():
    existantes = {f.code: f for f in Filiere.query.all()}
    for annee in (1, 2):
        ancien_code, code = f"GL{annee}", f"IL{annee}"
        filiere = existantes.get(ancien_code)
        if filiere and filiere.nom == f"Génie logiciel {annee}" and code not in existantes:
            filiere.code, filiere.nom = code, CATALOGUE[code]
            existantes[code] = filiere

    reseaux = existantes.get("RT1")
    if reseaux and reseaux.nom == "Réseaux et télécoms 1":
        a_des_etudiants = Etudiant.query.filter_by(filiere_id=reseaux.id).first() is not None
        a_des_seances = db.session.query(seance_filiere.c.filiere_id).filter(
            seance_filiere.c.filiere_id == reseaux.id
        ).first() is not None
        if not a_des_etudiants and not a_des_seances:
            db.session.delete(reseaux)

    db.session.add_all(Filiere(code=code, nom=nom) for code, nom in CATALOGUE.items() if code not in existantes)
    db.session.commit()
