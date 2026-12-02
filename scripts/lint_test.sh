#!/usr/bin/env bash
# Lint puis tests d'un dépôt de job, selon son type. Même commande en CI et en local.
# Usage : lint_test.sh <python|dbt|notebook> [dossier_kraken]
#
#   type      lint            tests                     preuve (dans reports/)
#   python    ruff            pytest                    junit.xml
#   dbt       sqlfluff        dbt build (run + test)    run_results.json, manifest.json
#   notebook  nbqa ruff       exécution papermill       main.out.ipynb (notebook exécuté)
#
# La porte qualité (tests/test_quality.py) est lancée à part, par quality_gate.sh.
set -euo pipefail

TYPE="${1:?type de job requis (python, dbt, notebook)}"
KRAKEN_DIR="${2:-.kraken}"

# Versions des outils de la plateforme (épinglées : même résultat partout).
PYTEST_VERSION="8.4.2"
RUFF_VERSION="0.14.3"
SQLFLUFF_VERSION="3.4.2"
NBQA_VERSION="1.9.1"
PAPERMILL_VERSION="2.6.0"
IPYKERNEL_VERSION="6.29.5"
DBT_DUCKDB_VERSION="1.9.1"

REPORTS="reports"
mkdir -p "$REPORTS"

section() { echo "::group::$*"; }
end() { echo "::endgroup::"; }

# Dépendances du job : requirements.txt (exécution) puis requirements-dev.txt (tests), s'ils existent.
install_job_deps() {
  section "Dépendances du job"
  [ -f requirements.txt ] && pip install -q -r requirements.txt
  [ -f requirements-dev.txt ] && pip install -q -r requirements-dev.txt
  end
}

case "$TYPE" in
  python)
    install_job_deps
    python -c "import pytest" 2>/dev/null || pip install -q "pytest==${PYTEST_VERSION}"
    command -v ruff >/dev/null || pip install -q "ruff==${RUFF_VERSION}"

    section "Lint : ruff"
    ruff check . --extend-exclude "$KRAKEN_DIR"
    end

    section "Tests : pytest"
    pytest -q --ignore="$KRAKEN_DIR" --ignore=tests/test_quality.py \
      --junitxml="$REPORTS/junit.xml"
    end
    ;;

  dbt)
    [ -f profiles.yml ] || { echo "ERREUR : un job dbt doit fournir profiles.yml (adapter DuckDB) à la racine." >&2; exit 1; }
    # Sans requirements.txt, l'adapter DuckDB par défaut de la plateforme.
    [ -f requirements.txt ] || pip install -q "dbt-duckdb==${DBT_DUCKDB_VERSION}"
    install_job_deps
    pip install -q "sqlfluff==${SQLFLUFF_VERSION}"

    section "Lint : sqlfluff"
    sqlfluff lint models --dialect duckdb --templater jinja
    end

    section "Tests : dbt build (seeds + run + test)"
    export DBT_PROFILES_DIR="$PWD"
    dbt build
    end
    cp target/run_results.json target/manifest.json "$REPORTS/" 2>/dev/null || true
    ;;

  notebook)
    install_job_deps
    pip install -q "nbqa==${NBQA_VERSION}" "ruff==${RUFF_VERSION}" \
      "papermill==${PAPERMILL_VERSION}" "ipykernel==${IPYKERNEL_VERSION}"

    section "Lint : nbqa ruff"
    nbqa ruff main.ipynb
    end

    section "Tests : exécution papermill (smoke run)"
    export OUTPUT_DIR="${OUTPUT_DIR:-output}"
    mkdir -p "$OUTPUT_DIR"
    papermill --log-output main.ipynb "$REPORTS/main.out.ipynb"
    end
    ;;

  *)
    echo "ERREUR : type de job inconnu : $TYPE" >&2
    exit 1
    ;;
esac
