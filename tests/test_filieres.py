from datetime import date, time

import pytest

from app import create_app
from models import db, Enseignant, Etudiant, Filiere, Seance


@pytest.fixture
def app():
    return create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite://"})


def test_catalogue_complet_sur_une_nouvelle_base(app):
    programmes = {
        "MGSI": "Management et gouvernance des systèmes d’information",
        "SITCN": "Sécurité IT et confiance numérique",
        "SDBDIA": "SDBDIA",
        "IL": "Ingénierie logicielle",
        "DEIS": "DEIS",
    }
    attendues = {"CP1": "Cycle préparatoire — 1re année"}
    for code, nom in programmes.items():
        for i, annee in enumerate(("1re année", "2e année", "3e année"), start=1):
            attendues[f"{code}{i}"] = f"{nom} — {annee}"
    with app.app_context():
        assert {f.code: f.nom for f in Filiere.query} == attendues
    page = app.test_client().get("/inscription").get_data(as_text=True)
    assert all(f'value="{code}"' in page and nom in page for code, nom in attendues.items())


@pytest.mark.parametrize("reseaux_utilisee", [False, True])
def test_synchronisation_conserve_les_liens_et_les_groupes_existants(app, reseaux_utilisee):
    with app.app_context():
        Filiere.query.delete()
        logiciel = Filiere(code="GL1", nom="Génie logiciel 1")
        reseaux = Filiere(code="RT1", nom="Réseaux et télécoms 1")
        demo = Filiere(code="DEMOJ", nom="Demo justificatifs")
        enseignant = Enseignant(prenom="Nadia", nom="Exemple", email="prof@example.test", mot_de_passe_hash="x")
        etudiant = Etudiant(prenom="Lina", nom="Exemple", email="lina@example.test", mot_de_passe_hash="x", filiere=logiciel)
        db.session.add_all([logiciel, reseaux, demo, enseignant, etudiant])
        db.session.flush()
        groupes = [logiciel, reseaux] if reseaux_utilisee else [logiciel]
        seance = Seance(enseignant_id=enseignant.id, date=date(2026, 11, 25), heure_debut=time(8),
                        heure_fin=time(9), filieres=groupes)
        db.session.add(seance)
        db.session.commit()
        logiciel_id, enseignant_id = logiciel.id, enseignant.id

    runner = app.test_cli_runner()
    for _ in range(2):
        resultat = runner.invoke(args=["synchroniser-filieres"])
        assert resultat.exit_code == 0, resultat.output

    with app.app_context():
        assert Filiere.query.filter_by(code="IL1").one().id == logiciel_id
        assert Etudiant.query.one().filiere_id == logiciel_id
        assert {f.code for f in Seance.query.filter_by(enseignant_id=enseignant_id).one().filieres} == (
            {"IL1", "RT1"} if reseaux_utilisee else {"IL1"}
        )
        assert Filiere.query.filter_by(code="DEMOJ").one().nom == "Demo justificatifs"
        assert Filiere.query.count() == (18 if reseaux_utilisee else 17)
