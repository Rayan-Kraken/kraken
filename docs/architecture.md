# Architecture de Kraken

Objectif : **aucun geste manuel entre un commit et une exécution planifiée.**
Un `git push` sur `main` d'un dépôt de job suffit pour que le job tourne dans Airflow, à l'heure prévue, avec une image testée et traçable.

## Schéma

```mermaid
flowchart LR
    subgraph job["Dépôt de job (Rayan-Kraken/kraken-sample-*)"]
        code["code + kraken.yml"]
        caller[".github/workflows/ci.yml<br/>(appelant, 15 lignes)"]
    end

    subgraph kraken["Rayan-Kraken/kraken (plateforme)"]
        wf[".github/workflows/kraken.yml<br/>(workflow réutilisable)"]
        scripts["scripts/ detect · lint_test · quality_gate · render_dag · deploy"]
        images["images/&lt;type&gt;/ Dockerfile.standalone · Dockerfile.base"]
        schema["schema/kraken.schema.json"]
    end

    ghcr[("GHCR<br/>ghcr.io/rayan-kraken/&lt;job&gt;:&lt;sha&gt;")]
    deploy[("Rayan-Kraken/deployments<br/>dags/dev/&lt;job&gt;-dev.py")]

    subgraph local["Machine Airflow (airflow/docker-compose.yml)"]
        gitsync["git-sync (30 s)"]
        airflow["Airflow 3<br/>DockerOperator"]
        run["conteneur du job"]
    end

    code -- push / PR --> caller
    caller -- uses --> wf
    wf --> scripts
    wf -- build --> images
    wf -- push (main) --> ghcr
    wf -- "commit du DAG (deploy key)" --> deploy
    deploy -- pull --> gitsync --> airflow
    airflow -- "docker run image@sha256" --> run
    ghcr -. pull .-> run
```

Mode **pull** (GitOps) : la CI ne se connecte jamais à Airflow. Elle écrit l'état voulu dans `deployments` ; Airflow le lit.

## Dépôts

| Dépôt | Rôle | Qui écrit sur `main` |
|---|---|---|
| `kraken` | plateforme : workflow réutilisable, scripts, images, schéma, Airflow, docs | PR + CI verte |
| `deployments` | état déployé : uniquement les DAGs générés par la CI | **la CI seule** (deploy keys en bypass du ruleset) ; humains par PR |
| `kraken-sample-*` | dépôts de jobs (python, dbt, notebook + variantes cassées) | PR + checks `kraken / detect`, `kraken / lint-test` et `kraken / build-push` |

## Étapes du pipeline

```
detect → lint-test → build-push → deploy
```

| Job | Ce qu'il fait | Échec si… |
|---|---|---|
| `detect` | `scripts/detect.py` : type du job ; validation de `kraken.yml` contre le schéma | aucun type ou plusieurs ; manifeste invalide |
| `lint-test` | `scripts/lint_test.sh` (lint puis tests selon le type), porte qualité (`scripts/quality_gate.sh`), rapports en artefact `test-report` | lint, test, ou contrôle qualité en échec |
| `build-push` | build (Dockerfile du job, sinon `images/<type>/Dockerfile.standalone`), **scan Trivy** (CVE critiques corrigeables), push GHCR taguée par SHA + labels OCI | build ou scan en échec |
| `deploy` | `scripts/deploy.sh` : `render_dag.py` génère le DAG, commit dans `deployments` (rebase + retry) | secret absent, commit qui n'est plus le dernier de `main`, manifeste invalide |

Chaque job dépend du précédent (`needs`) : un échec arrête tout, **ni image publiée, ni déploiement**.

| Type | Lint | Tests | Preuve publiée |
|---|---|---|---|
| python | ruff | pytest (+ porte qualité `tests/test_quality.py`) | `junit.xml`, `junit-quality.xml` |
| dbt | sqlfluff (DuckDB) | `dbt build` (seeds + run + test) | `run_results.json`, `manifest.json` |
| notebook | nbqa ruff | exécution papermill (smoke run) | `main.out.ipynb` (notebook exécuté) |

## Déclencheurs

| Événement (dépôt de job) | detect | lint-test | build | push GHCR | deploy |
|---|---|---|---|---|---|
| `pull_request` | ✓ | ✓ | ✓ | — | — |
| `push` sur une branche | ✓ | ✓ | ✓ | — | — |
| `push` sur `main` (merge) | ✓ | ✓ | ✓ | ✓ | ✓ si `kraken.yml` existe |

Dans `kraken` : chaque PR et push sur `main` lance `ci.yml` (tests des scripts, images des 3 types) ; sur `main`, les images de base `ghcr.io/rayan-kraken/kraken-<type>` (`:latest` et `:<sha>`) sont publiées.

## Manifeste `kraken.yml`

| Champ | Type | Obligatoire | Défaut | Dans le DAG |
|---|---|---|---|---|
| `schedule` | cron à 5 champs ou `@daily`… (UTC) | oui | — | `schedule` |
| `retries` | entier 0–10 | non | 0 | `default_args.retries` |
| `retry_delay_minutes` | entier 1–1440 | non | 5 | `default_args.retry_delay` |
| `timeout_minutes` | entier 1–1440 | non | 60 | `execution_timeout` |
| `env` | map `NOM: "valeur"` (non secrète) | non | `{}` | `environment` du conteneur |

Validé dans `detect` contre `schema/kraken.schema.json` (+ bornes de chaque champ cron). Les secrets vont dans les Connections / Variables Airflow, jamais dans le dépôt ni le manifeste.

## Traçabilité

```
commit 3f9a2c1 → image ghcr.io/rayan-kraken/<job>:3f9a2c1… (labels revision + source)
              → DAG dags/dev/<job>-dev.py : image=…@sha256:<digest>, tag commit:3f9a2c1…
              → commit « deploy(dev): <job>@3f9a2c1 » dans deployments (lien vers le run)
```

Le DAG référence l'image **par digest** (`@sha256:`) : un tag peut être réécrit, un digest non. L'image déployée est exactement celle qui a passé la CI.

## Images

| | `Dockerfile.standalone` | `Dockerfile.base` |
|---|---|---|
| Usage | job sans Dockerfile, construit avec le dépôt de job comme contexte | `FROM ghcr.io/rayan-kraken/kraken-<type>` dans le Dockerfile du job |
| Mécanisme | `COPY` direct | instructions `ONBUILD` (se construit seule : `docker build - < Dockerfile.base`) |

Communs : base officielle `python:3.12-slim`, utilisateur non-root (`uid 1000`), dépendances avant le code (cache des couches), `pip --no-cache-dir`, `.dockerignore` (ni tests, ni `.git`, ni secrets), configuration par variables d'environnement (`OUTPUT_DIR`, `DBT_PROFILES_DIR`).
