# Preuves d'exécution

Chaque run publie l'artefact **`test-report`** (en bas de la page du run, section *Artifacts*), y compris quand un test échoue.

| Dépôt | Attendu | Contenu de `test-report` | Runs |
|---|---|---|---|
| `kraken-sample-python` | vert jusqu'à `deploy` | `junit.xml`, `junit-quality.xml` | [Actions](https://github.com/Rayan-Kraken/kraken-sample-python/actions) |
| `kraken-sample-dbt` | vert jusqu'à `deploy` | `run_results.json`, `manifest.json` | [Actions](https://github.com/Rayan-Kraken/kraken-sample-dbt/actions) |
| `kraken-sample-notebook` | vert jusqu'à `deploy` | `main.out.ipynb` (notebook exécuté) | [Actions](https://github.com/Rayan-Kraken/kraken-sample-notebook/actions) |
| `kraken-sample-python-broken-test` | rouge sur `lint-test` | `junit.xml` avec le test en échec | [Actions](https://github.com/Rayan-Kraken/kraken-sample-python-broken-test/actions) |
| `kraken-sample-python-broken-manifest` | rouge sur `detect` (manifeste invalide) | — | [Actions](https://github.com/Rayan-Kraken/kraken-sample-python-broken-manifest/actions) |
| `kraken-sample-two-types` | rouge sur `detect` (2 types) | — | [Actions](https://github.com/Rayan-Kraken/kraken-sample-two-types/actions) |
| `kraken` (plateforme) | vert | `junit.xml` des scripts | [Actions](https://github.com/Rayan-Kraken/kraken/actions) |

## Déploiements

- Journal des déploiements : [historique de `deployments`](https://github.com/Rayan-Kraken/deployments/commits/main) — un commit `deploy(dev): <job>@<sha>` par déploiement, avec le lien du run.
- Images : [paquets GHCR de l'organisation](https://github.com/orgs/Rayan-Kraken/packages).

## Merge bloqué

Une PR qui casse un test, la porte qualité ou le manifeste ne peut pas être fusionnée : les checks `kraken / detect`, `kraken / lint-test` et `kraken / build-push` sont requis par le ruleset de `main`.
Démonstration : PR « doublon » de `kraken-sample-python` (station Bastide passée de 6 à 5) — `kraken / lint-test` rouge sur `test_integration_station_id_is_unique`, fusion bloquée, `junit-quality.xml` dans l'artefact.
