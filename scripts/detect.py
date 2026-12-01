"""Détecte le type d'un dépôt de job Kraken : python, dbt ou notebook.

Usage : python scripts/detect.py [DOSSIER]

Affiche le type sur la sortie standard (et l'écrit dans $GITHUB_OUTPUT en CI).
Code de sortie 1 si aucun type, ou plusieurs, ne correspondent.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# Fichiers qui doivent TOUS être présents à la racine pour reconnaître un type.
JOB_TYPES: dict[str, tuple[str, ...]] = {
    "python": ("requirements.txt", "app/main.py"),
    "dbt": ("dbt_project.yml",),
    "notebook": ("main.ipynb",),
}


class DetectionError(Exception):
    """Le dépôt ne correspond pas à exactement un type de job."""


def matching_types(root: Path) -> list[str]:
    return [
        job_type
        for job_type, markers in JOB_TYPES.items()
        if all((root / marker).is_file() for marker in markers)
    ]


def detect(root: Path) -> str:
    if not root.is_dir():
        raise DetectionError(f"dossier introuvable : {root}")

    found = matching_types(root)
    if not found:
        expected = " ; ".join(f"{t} = {' + '.join(m)}" for t, m in JOB_TYPES.items())
        raise DetectionError(f"aucun type de job reconnu dans {root} (attendu : {expected})")
    if len(found) > 1:
        raise DetectionError(
            f"plusieurs types de job détectés dans {root} : {', '.join(found)} ; "
            "un dépôt de job doit correspondre à exactement un type"
        )
    return found[0]


def write_github_output(key: str, value: str) -> None:
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as fh:
            fh.write(f"{key}={value}\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("path", nargs="?", default=".", help="racine du dépôt de job")
    args = parser.parse_args(argv)

    try:
        job_type = detect(Path(args.path))
    except DetectionError as exc:
        print(f"ERREUR : {exc}", file=sys.stderr)
        return 1

    print(job_type)
    write_github_output("type", job_type)
    return 0


if __name__ == "__main__":
    sys.exit(main())
