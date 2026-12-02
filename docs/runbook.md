# Runbook Kraken

## Déployer un changement

1. Branche courte depuis `main` à jour : `git switch main && git pull && git switch -c <branche>`.
2. Commit, `git push -u origin <branche>`, ouvrir la PR.
3. Attendre les checks `kraken / detect`, `kraken / lint-test` et `kraken / build-push` (≈ 2 min) ; review ; merge.
4. Sur `main`, la CI pousse l'image sur GHCR puis le DAG dans `deployments` (commit `deploy(dev): <job>@<sha>`).
5. git-sync le récupère en ≤ 30 s ; le DAG apparaît dans Airflow (http://localhost:8080).

Aucun autre geste : pas de build local, pas de copie de DAG, pas de tag à mettre à jour.

## Revenir en arrière (rollback)

La source de vérité est le **manifeste du dépôt de job** : on revient en arrière **dans le dépôt de job**, jamais dans `deployments` (un revert dans `deployments` seul est écrasé au prochain déploiement).

```bash
git switch main && git pull
git log --oneline -5                       # repérer le commit fautif (pas le merge)
git switch -c rollback-<sujet>
git revert --no-edit <sha>
git push -u origin rollback-<sujet>        # PR → checks → merge
```

La CI reconstruit l'image sous le nouveau SHA et redéploie le DAG. Relancer un vieux run n'est **pas** un rollback : `deploy` refuse tout commit qui n'est plus le dernier de `main`.

## Ajouter un job

1. Créer le dépôt **public** dans l'organisation `Rayan-Kraken`, avec à la racine exactement un des marqueurs :
   - python : `requirements.txt` + `app/main.py` (lancé par `python -m app.main`) ;
   - dbt : `dbt_project.yml` + `profiles.yml` (adapter DuckDB) ;
   - notebook : `main.ipynb`.
2. Copier `templates/ci-caller.yml` dans `.github/workflows/ci.yml`.
3. Ajouter un `kraken.yml` (voir `docs/architecture.md`, section Manifeste).
4. Deploy key :
   ```bash
   ssh-keygen -t ed25519 -N "" -C <job> -f ~/kraken-<job>
   gh repo deploy-key add ~/kraken-<job>.pub -R Rayan-Kraken/deployments --allow-write -t <job>
   gh secret set KRAKEN_DEPLOY_KEY -R Rayan-Kraken/<job> < ~/kraken-<job>
   rm ~/kraken-<job> ~/kraken-<job>.pub
   ```
5. Pousser sur `main`, puis passer le paquet GHCR `<job>` en **public** (Package settings → Change visibility), sinon Airflow ne peut pas le tirer.
6. Ruleset sur `main` : PR obligatoire, checks `kraken / detect`, `kraken / lint-test` et `kraken / build-push`.
7. Dans Airflow : activer le DAG `<job>-dev` (un nouveau DAG est en pause).

## Lancer Airflow

```bash
cd airflow
docker compose up -d --build        # Airflow + git-sync de Rayan-Kraken/deployments
docker compose logs -f git-sync     # « updated successfully »
docker compose exec airflow airflow dags list
docker compose exec airflow airflow dags list-import-errors
docker compose down                 # arrêt (l'historique SQLite est perdu)
```

## Problèmes fréquents

| Symptôme | Cause | Correction |
|---|---|---|
| `detect` : « plusieurs types de job détectés » | deux marqueurs à la racine | n'en garder qu'un |
| `detect` : `schedule invalide`, `retries doit être un entier…` | manifeste invalide | corriger `kraken.yml` par PR |
| `deploy` : `KRAKEN_DEPLOY_KEY est absent` | secret manquant ou non transmis par `ci.yml` | `gh secret set` ; appelant conforme au modèle |
| `deploy` : `Permission denied (publickey)` | clé mal copiée ou deploy key absente | régénérer la paire (étape 4) |
| `deploy` : « n'est pas le dernier commit de main » | vieux run relancé | suivre le dernier run ; rollback = revert |
| Airflow : `unauthorized` au pull | paquet GHCR privé | le passer en public |
| Airflow : run bloqué en `queued` | DAG en pause | l'activer |
| `build-push` : scan Trivy en échec | CVE critique corrigeable dans l'image | mettre à jour la dépendance ou l'image de base |

> Pourquoi `kraken / detect` est un check requis : quand `detect` échoue (manifeste invalide, deux types), `lint-test` et `build-push` sont *skipped*, et GitHub considère un check *skipped* comme satisfait. Sans `detect` dans la liste, ces PR seraient fusionnables.
