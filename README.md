# Kraken

Plateforme de déploiement de jobs data : **aucun geste manuel entre un commit et une exécution planifiée.**

```
dépôt de job ─push─▶ ci.yml ─uses─▶ kraken.yml : detect → lint-test → build-push (GHCR :sha) → deploy
                                                                                     │
                                       Airflow ◀─git-sync─ deployments/dags/dev/<job>-dev.py ◀┘
```

## Contenu

| Chemin | Rôle |
|---|---|
| `.github/workflows/kraken.yml` | workflow réutilisable appelé par chaque dépôt de job |
| `.github/workflows/ci.yml` | CI de la plateforme : tests, images des 3 types, images de base |
| `scripts/detect.py` | détecte le type de job (python, dbt, notebook) |
| `scripts/lint_test.sh` | lint + tests selon le type (même commande en local et en CI) |
| `scripts/quality_gate.sh` | porte qualité des données (`tests/test_quality.py` du job) |
| `scripts/deploy.sh` | rendu du DAG et commit dans `deployments` (rebase + retry) |
| `scripts/render_dag.py` | génère le DAG Airflow depuis le manifeste `kraken.yml` |
| `schema/kraken.schema.json` | schéma du manifeste |
| `images/<type>/Dockerfile.standalone` | image d'un job sans Dockerfile |
| `images/<type>/Dockerfile.base` | image de base ONBUILD |
| `airflow/` | Airflow + git-sync sur le dépôt `deployments` |
| `templates/ci-caller.yml` | le `ci.yml` à copier dans un dépôt de job |
| `examples/` | un job d'exemple par type |
| `docs/strategy.md` | veille et choix d'outillage |
| `docs/architecture.md` | schéma, étapes du pipeline, déclencheurs, manifeste |
| `docs/runbook.md` | déployer, rollback, ajouter un job, dépannage |
| `docs/preuves.md` | liens vers les runs et artefacts de CI |

## Types de jobs

| Type | Détecté par | Lancé par |
|---|---|---|
| python | `requirements.txt` + `app/main.py` | `python -m app.main` |
| dbt | `dbt_project.yml` + `profiles.yml` (DuckDB) | `dbt build` |
| notebook | `main.ipynb` | `papermill main.ipynb $OUTPUT_DIR/main.out.ipynb` |

Exactement un type doit correspondre, sinon la CI échoue avec un message explicite. Un `Dockerfile` à la racine du job remplace l'image standalone.

## Ajouter un job

Voir [docs/runbook.md](docs/runbook.md#ajouter-un-job).

## En local

```bash
py -m pip install -r requirements-dev.txt
py -m pytest -q && py -m ruff check .
py scripts/detect.py examples/dbt-job
py scripts/render_dag.py --check examples/python-job/kraken.yml

# image d'un exemple
cp images/.dockerignore examples/dbt-job/
docker build -f images/dbt/Dockerfile.standalone -t ex-dbt examples/dbt-job
docker run --rm ex-dbt

# Airflow (http://localhost:8080)
cd airflow && docker compose up -d --build
```
