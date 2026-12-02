#!/usr/bin/env bash
# Lint + tests d'un dépôt de job, selon son type. Lancé par la CI (et en local).
# Usage : lint_test.sh <python|dbt|notebook> [dossier_kraken]
# Écrit les rapports JUnit dans reports/.
set -euo pipefail

TYPE="${1:?type de job requis (python, dbt, notebook)}"
KRAKEN_DIR="${2:-.kraken}"

PYTEST_VERSION="8.4.2"
RUFF_VERSION="0.14.3"
DBT_DUCKDB_VERSION="1.9.1"

mkdir -p reports

install_python_deps() {
  if [ -f requirements-dev.txt ]; then
    pip install -q -r requirements-dev.txt
  elif [ -f requirements.txt ]; then
    pip install -q -r requirements.txt
  fi
  # Outils de la plateforme, si le dépôt ne les fournit pas.
  python -c "import pytest" 2>/dev/null || pip install -q "pytest==${PYTEST_VERSION}"
  command -v ruff >/dev/null || pip install -q "ruff==${RUFF_VERSION}"
}

run_ruff() {
  ruff check . --extend-exclude "${KRAKEN_DIR}"
}

run_pytest() {
  # Code 5 = aucun test collecté : on ne bloque pas un dépôt sans tests.
  set +e
  pytest -q --ignore="${KRAKEN_DIR}" --junitxml=reports/junit.xml
  local code=$?
  set -e
  if [ "$code" -eq 5 ]; then
    echo "Aucun test trouvé."
    return 0
  fi
  return "$code"
}

case "$TYPE" in
  python)
    install_python_deps
    run_ruff
    run_pytest
    ;;
  notebook)
    install_python_deps
    pip install -q nbformat
    run_ruff  # ruff analyse aussi les .ipynb
    python -c "import nbformat; nbformat.validate(nbformat.read('main.ipynb', as_version=4)); print('main.ipynb : format valide')"
    run_pytest
    ;;
  dbt)
    if [ -f requirements.txt ]; then
      pip install -q -r requirements.txt
    else
      pip install -q "dbt-duckdb==${DBT_DUCKDB_VERSION}"
    fi
    profiles_dir="${KRAKEN_DIR}/images/dbt"
    [ -f profiles.yml ] && profiles_dir="."
    export OUTPUT_DIR="${OUTPUT_DIR:-output}"
    mkdir -p "$OUTPUT_DIR"
    # build = seeds + modèles + tests de données, sur une base DuckDB locale et jetable.
    dbt build --profiles-dir "$profiles_dir"
    cp target/run_results.json reports/ 2>/dev/null || true
    ;;
  *)
    echo "ERREUR : type de job inconnu : $TYPE" >&2
    exit 1
    ;;
esac
