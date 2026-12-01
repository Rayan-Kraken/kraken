# Stratégie d'intégration continue — Kraken (v1)

## 1. Le besoin

L'équipe data déploie ses jobs à la main : image construite sur un portable, DAG copié dans Airflow, tag oublié. Kraken doit garantir **aucun geste manuel entre un commit et une exécution planifiée**, pour trois types de jobs (python, dbt, notebook) :

| Besoin | Conséquence sur l'outillage |
|---|---|
| Une seule CI pour tous les dépôts de jobs | factoriser le pipeline (workflow réutilisable / template) |
| Traçabilité commit → image → DAG | registry d'images, tag = SHA, déploiement par digest |
| Quality gate avant `main` | checks obligatoires sur les PR, branche protégée |
| Planifier, relancer, borner, observer les jobs | un orchestrateur (pas un simple cron) |
| Déployer sans ouvrir d'accès entrant à l'orchestrateur | GitOps en mode *pull* |
| Coût nul pour l'école, peu de maintenance | SaaS ou auto-hébergement léger |

## 2. Critères (fixés avant de comparer)

1. **Efficacité** : temps entre push et résultat, parallélisme, cache.
2. **Maintenabilité** : un seul endroit à modifier, configuration versionnée, lisibilité.
3. **Coût** : licences, infrastructure, temps d'administration.
4. **Sécurité** : gestion des secrets, moindre privilège, surface d'attaque.
5. **Écosystème** : briques réutilisables, intégration avec le registry et Git.
6. **Courbe d'apprentissage** pour une équipe data (Python, YAML).
7. *Orchestrateur seulement* : **observabilité** et **reprise sur échec**.

## 3. Outil de CI : GitHub Actions (vs GitLab CI, Jenkins)

| Critère | GitHub Actions | GitLab CI | Jenkins |
|---|---|---|---|
| Efficacité | runners hébergés, jobs parallèles, cache `actions/cache` et `type=gha` pour Docker | équivalent (runners partagés, cache) | dépend des agents qu'on maintient |
| Maintenabilité | **workflows réutilisables** (`workflow_call`) : une CI pour N dépôts | `include:` / CI components | bibliothèques partagées Groovy |
| Coût | gratuit et illimité sur dépôts publics (runners standards) | quota de minutes selon le plan | gratuit en licence, coût d'un serveur + maintenance |
| Sécurité | `GITHUB_TOKEN` éphémère, bloc `permissions:`, secrets d'environnement avec approbation, OIDC | variables protégées, environnements | dépend des plugins et des mises à jour du serveur |
| Écosystème | marketplace ; GHCR intégré au même compte | registry intégré | très large catalogue de plugins |
| Prise en main | YAML | YAML | Groovy / UI, plus d'administration |

**Décision : GitHub Actions.** Le code est sur GitHub : CI, registry (GHCR), protection de branches, environnements et deploy keys sont au même endroit, sans serveur à maintenir. `workflow_call` répond directement au besoin « une CI pour tous les jobs ».

**Ce qu'on perd :** dépendance à GitHub (migration coûteuse), runners hébergés non configurables, quotas si les dépôts deviennent privés. Jenkins garderait la maîtrise totale de l'infrastructure, au prix d'un serveur à administrer.

## 4. Orchestrateur : Airflow (vs Kestra, Dagster, cron)

| Critère | Airflow | Kestra | Dagster | cron |
|---|---|---|---|---|
| Définition | DAG en Python | flows en YAML | assets en Python | une ligne crontab |
| Lancer une image | `DockerOperator` (provider officiel) | plugin Docker officiel | `dagster-docker` | `docker run` à la main |
| Retries / timeout | déclaratifs par tâche | déclaratifs | déclaratifs | à coder |
| Observabilité | interface web, logs par tâche, historique des runs | interface web, éditeur intégré | interface centrée sur les assets | aucune |
| Déploiement GitOps | dossier de DAGs + git-sync | flows synchronisés depuis Git | code location à redéployer | — |
| Écosystème | standard du marché, très nombreux providers | plus récent | en croissance | universel |

**Décision : Airflow 3.** Un job Kraken = 1 DAG = 1 tâche `DockerOperator` : Airflow ne connaît que l'image, quel que soit le type (python, dbt, notebook). Les DAGs étant de simples fichiers Python, la CI peut les **générer** et les pousser dans un dépôt Git que git-sync recopie : c'est le déploiement GitOps voulu.

**Ce qu'on perd :** Airflow est lourd (~1,2 Go en local, plusieurs composants en production) et son modèle orienté tâches ignore la notion d'asset (lignage des données) que Dagster apporte. Kestra serait plus simple à déclarer en YAML mais a un écosystème plus jeune. `cron` est écarté : ni retries, ni historique, ni interface.

## 5. Choix d'architecture

- **Workflow réutilisable** `kraken/.github/workflows/kraken.yml` : `detect → lint-test → build-push → deploy-dev`. Un dépôt de job n'a qu'un `ci.yml` de 15 lignes (`templates/ci-caller.yml`) et un manifeste `kraken.yml`.
- **Détection** (`scripts/detect.py`) : exactement un type parmi python (`requirements.txt` + `app/main.py`), dbt (`dbt_project.yml`), notebook (`main.ipynb`) ; sinon erreur explicite et CI rouge.
- **Images** : `images/<type>/Dockerfile.standalone` (job sans Dockerfile) et `Dockerfile.base` (ONBUILD, publiée sur GHCR). Base `python:3.12-slim`, dépendances avant le code (cache), utilisateur non-root, configuration par variables d'environnement, sortie dans `OUTPUT_DIR`. Un job peut fournir son propre `Dockerfile`, qui a priorité.
- **Quality gates** : ruff + pytest (python, notebook), validation `nbformat` (notebook), `dbt build` avec tests de données (dbt), validation du manifeste par JSON Schema (`schema/kraken.schema.json`), rapports en artefact même en cas d'échec, `main` protégée (PR + checks + 1 review).
- **Traçabilité** : image taguée par SHA, labels OCI `revision` et `source` ; le DAG référence l'image **par digest** (`@sha256:`) et porte le tag `commit:<sha>`.
- **Déploiement GitOps (pull)** : la CI écrit `dags/<env>/<job>-<env>.py` dans `deployments` avec une **deploy key** limitée à ce dépôt ; Airflow le lit via git-sync en lecture seule. Rollback = `git revert` dans le dépôt de job (le manifeste est la source de vérité).
- **Garde-fous** : un vieux run relancé ne peut pas redéployer (seul le dernier commit de `main` est déployé), `concurrency` sérialise les déploiements d'un même job.

## 6. Modèle de collaboration

| Rôle | Responsabilités dans Kraken |
|---|---|
| Dev | code du job, tests unitaires, Dockerfile éventuel |
| Data engineer | manifeste `kraken.yml` (planification), tests de données dbt |
| Plateforme | dépôt `kraken` : workflow, images, scripts, schéma, Airflow, secrets |
| Qualité | gates, revues de PR, critères d'acceptation |

Flux : branche courte → PR → checks verts → review → merge `main` → déploiement automatique.

## 7. Sources

- GitHub Actions — workflows réutilisables : https://docs.github.com/actions/sharing-automations/reusing-workflows
- GitHub — rulesets : https://docs.github.com/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets
- GitHub — facturation Actions (gratuit sur dépôts publics) : https://docs.github.com/billing/managing-billing-for-your-products/managing-billing-for-github-actions/about-billing-for-github-actions
- GitLab CI : https://docs.gitlab.com/ci/ — Jenkins : https://www.jenkins.io/doc/
- Airflow — DockerOperator : https://airflow.apache.org/docs/apache-airflow-providers-docker/stable/
- Kestra : https://kestra.io/docs — Dagster : https://docs.dagster.io/
- git-sync : https://github.com/kubernetes/git-sync
- CNCF Landscape : https://landscape.cncf.io/
