# Kraken

Plateforme de déploiement de jobs data : **aucun geste manuel entre un commit et une exécution planifiée.**

```
dépôt de job ─push─▶ ci.yml ─uses─▶ kraken.yml : detect → lint-test → build-push (GHCR :sha) → deploy-dev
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
| `scripts/render_dag.py` | génère le DAG Airflow depuis le manifeste `kraken.yml` |
| `schema/kraken.schema.json` | schéma du manifeste |
| `images/<type>/Dockerfile.standalone` | image d'un job sans Dockerfile |
| `images/<type>/Dockerfile.base` | image de base ONBUILD |
| `airflow/` | Airflow + git-sync sur le dépôt `deployments` |
| `templates/ci-caller.yml` | le `ci.yml` à copier dans un dépôt de job |
| `examples/` | un job d'exemple par type |
| `docs/strategy.md` | veille et choix d'outillage |

## Types de jobs

| Type | Détecté par | Lancé par |
|---|---|---|
| python | `requirements.txt` + `app/main.py` | `python -m app.main` |
| dbt | `dbt_project.yml` (`profile: kraken`) | `dbt build` (DuckDB) |
| notebook | `main.ipynb` | `papermill main.ipynb $OUTPUT_DIR/main.out.ipynb` |

Exactement un type doit correspondre, sinon la CI échoue avec un message explicite. Un `Dockerfile` à la racine du job remplace l'image standalone.

## Ajouter un job

1. Copier `templates/ci-caller.yml` dans `.github/workflows/ci.yml` du dépôt de job.
2. Ajouter un manifeste `kraken.yml` :
   ```yaml
   schedule: "0 6 * * *"     # cron, UTC
   retries: 2
   retry_delay_minutes: 5
   timeout_minutes: 30
   env:                      # facultatif, valeurs non sensibles
     SOURCE_URL: data/stations.csv
   ```
3. Ajouter le secret `KRAKEN_DEPLOY_KEY` (clé privée de la deploy key de `deployments`).
4. Protéger `main` : PR obligatoire, checks `kraken / lint-test` et `kraken / build-push`.

## En local

```bash
py -m pip install -r requirements-dev.txt
py -m pytest -q && py -m ruff check .
py scripts/detect.py examples/dbt-job
py scripts/render_dag.py --check examples/python-job/kraken.yml

# image d'un exemple
cp images/.dockerignore examples/dbt-job/
docker build -f images/dbt/Dockerfile.standalone --build-context kraken=images -t ex-dbt examples/dbt-job
docker run --rm ex-dbt

# Airflow (http://localhost:8080)
cd airflow && docker compose up -d --build
```
