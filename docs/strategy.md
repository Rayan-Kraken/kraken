# Stratégie d'intégration continue — Kraken (v2)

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

Détail dans [architecture.md](architecture.md) ; procédures dans [runbook.md](runbook.md).

- **Organisation GitHub `Rayan-Kraken`**, tous dépôts publics : protection de branches, workflow réutilisable et GHCR gratuits.
- **Workflow réutilisable** `kraken/.github/workflows/kraken.yml` : `detect → lint-test → build-push → deploy`. Un dépôt de job n'écrit qu'un `ci.yml` de 15 lignes (`templates/ci-caller.yml`) et un manifeste `kraken.yml`. Les scripts sont lus à la version exacte du workflow appelé (`job.workflow_sha`) : un changement de la plateforme s'applique à tous les jobs au même moment, sans mélange de versions.
- **Une seule source de vérité par étape** : les scripts (`detect.py`, `lint_test.sh`, `quality_gate.sh`, `render_dag.py`, `deploy.sh`) contiennent la logique ; le YAML ne fait que les enchaîner. Les mêmes commandes tournent en local et en CI.
- **Détection** : exactement un type parmi python, dbt, notebook ; sinon erreur explicite qui liste les types trouvés.
- **Images** : `Dockerfile.standalone` (job sans Dockerfile) et `Dockerfile.base` (ONBUILD, publiée en `ghcr.io/rayan-kraken/kraken-<type>`). Base officielle `python:3.12-slim`, non-root, dépendances avant le code, sans cache pip.
- **Quality gates** (tous bloquants, checks requis par les rulesets) : lint (ruff / sqlfluff / nbqa ruff), tests (pytest / `dbt build` / papermill), validation du manifeste (JSON Schema), porte qualité des données (`tests/test_quality.py`), scan Trivy des CVE critiques. Rapports en artefact même en cas d'échec.
- **Traçabilité** : image taguée par SHA, labels OCI `revision` et `source` ; DAG épinglé **par digest** et portant le tag `commit:<sha>` ; chaque commit de `deployments` renvoie au run qui l'a produit.
- **Déploiement GitOps (pull)** : la CI écrit `dags/dev/<job>-dev.py` dans `deployments` avec une deploy key limitée à ce dépôt (une clé par dépôt de job, révocable seule) ; Airflow le lit via git-sync en lecture seule. Deux déploiements simultanés : rebase + retry. Rollback = `git revert` dans le dépôt de job.
- **Garde-fous** : seul le dernier commit de `main` est déployé (un vieux run relancé est refusé) ; `concurrency` sérialise les déploiements d'un même job.

## 6. Modèle de collaboration

| Rôle | Responsabilités dans Kraken |
|---|---|
| Dev | code du job, tests unitaires, Dockerfile éventuel |
| Data engineer | manifeste `kraken.yml` (planification), tests de données (dbt, porte qualité) |
| Plateforme | dépôt `kraken` : workflow, images, scripts, schéma, Airflow, secrets et deploy keys |
| Qualité | gates, revues de PR, critères d'acceptation |

Flux : branche courte → PR → checks verts (obligatoires) → review → merge `main` → déploiement automatique.

- **Rulesets** sur `main` de tous les dépôts : PR obligatoire, checks requis (`kraken / detect`, `kraken / lint-test`, `kraken / build-push` ; `lint-test` et `images (<type>)` pour `kraken`), suppression et force-push interdits.
- **`deployments`** : seule la CI (deploy keys en bypass) pousse sur `main` ; un humain passe par une PR.
- **Review** : en équipe, 1 approbation d'un autre membre (l'auteur ne peut pas approuver sa propre PR). Le groupe étant composé d'une seule personne, le nombre d'approbations requises est à 0 : la règle est prête à passer à 1 dès qu'un second membre rejoint l'organisation.

## 7. Sources

- GitHub Actions — workflows réutilisables : https://docs.github.com/actions/sharing-automations/reusing-workflows
- GitHub — rulesets : https://docs.github.com/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets
- GitHub — facturation Actions (gratuit sur dépôts publics) : https://docs.github.com/billing/managing-billing-for-your-products/managing-billing-for-github-actions/about-billing-for-github-actions
- GitLab CI : https://docs.gitlab.com/ci/ — Jenkins : https://www.jenkins.io/doc/
- Airflow — DockerOperator : https://airflow.apache.org/docs/apache-airflow-providers-docker/stable/
- Kestra : https://kestra.io/docs — Dagster : https://docs.dagster.io/
- git-sync : https://github.com/kubernetes/git-sync
- Trivy : https://trivy.dev/latest/docs/ — sqlfluff : https://docs.sqlfluff.com/ — nbQA : https://nbqa.readthedocs.io/ — papermill : https://papermill.readthedocs.io/
- CNCF Landscape : https://landscape.cncf.io/
