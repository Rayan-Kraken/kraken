#!/usr/bin/env bash
# Porte qualité des données : lance tests/test_quality.py si le dépôt de job en a un.
# Elle contrôle la SORTIE du job (doublons, valeurs manquantes…) : une donnée fausse bloque le merge.
# Rapport : reports/junit-quality.xml (publié en artefact, même en cas d'échec).
set -euo pipefail

if [ ! -f tests/test_quality.py ]; then
  echo "Pas de porte qualité (tests/test_quality.py absent)."
  exit 0
fi

mkdir -p reports
# Sélection par fichier, pas par marque : un test « quality » rangé ailleurs ne serait lancé par personne.
pytest -q tests/test_quality.py --junitxml=reports/junit-quality.xml
