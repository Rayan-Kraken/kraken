"""Génère le DAG Airflow d'un job à partir de son manifeste kraken.yml.

Exemples :
  # valider seulement le manifeste
  python scripts/render_dag.py --check kraken.yml

  # générer dags/dev/<job>-dev.py
  python scripts/render_dag.py --manifest kraken.yml --job kraken-bootstrap --type python \\
      --image ghcr.io/org/kraken-bootstrap@sha256:... --commit <sha> \\
      --source https://github.com/org/kraken-bootstrap --env dev --output-dir dags
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schema" / "kraken.schema.json"
ENVIRONMENTS = ("dev", "prod")
JOB_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
# Une image déployée doit être épinglée par digest : un tag peut être réécrit.
IMAGE_RE = re.compile(r"^[a-z0-9./_-]+@sha256:[0-9a-f]{64}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")

DAG_TEMPLATE = '''\
"""DAG généré par Kraken : ne pas modifier à la main.

Source : {source}
Commit : {commit}
"""

from datetime import datetime, timedelta

from airflow.providers.docker.operators.docker import DockerOperator
from airflow.sdk import DAG

with DAG(
    dag_id={dag_id!r},
    schedule={schedule!r},
    start_date=datetime(2026, 1, 1),
    catchup=False,
    default_args={{"retries": {retries}, "retry_delay": timedelta(minutes={retry_delay})}},
    tags={tags!r},
):
    DockerOperator(
        task_id="run_job",
        image={image!r},
        environment={environment!r},
        execution_timeout=timedelta(minutes={timeout}),
        mount_tmp_dir=False,
        auto_remove="success",
    )
'''


class ManifestError(Exception):
    """Manifeste absent, illisible ou invalide."""


def _describe(error) -> str:
    field = ".".join(str(p) for p in error.absolute_path) or "manifeste"
    if error.validator in ("minimum", "maximum", "type") and error.absolute_path:
        schema = error.schema
        if schema.get("type") == "integer" and "minimum" in schema:
            return (
                f"{field} doit être un entier entre {schema['minimum']} "
                f"et {schema['maximum']} (reçu {error.instance!r})"
            )
    if field == "schedule":
        return f"schedule invalide : {error.instance!r} (attendu : cron à 5 champs ou @daily…)"
    return f"{field} : {error.message}"


def load_manifest(path: Path) -> dict:
    if not path.is_file():
        raise ManifestError(f"manifeste introuvable : {path}")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ManifestError(f"YAML invalide dans {path} : {exc}") from exc
    if data is None:
        data = {}

    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    errors = sorted(Draft202012Validator(schema).iter_errors(data), key=lambda e: e.path)
    if errors:
        raise ManifestError(" ; ".join(_describe(e) for e in errors))

    _check_cron_bounds(data["schedule"])
    defaults = {k: v["default"] for k, v in schema["properties"].items() if "default" in v}
    return {**defaults, "env": {}, **data}


# minute, heure, jour du mois, mois, jour de la semaine
CRON_BOUNDS = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))
CRON_TOKEN_RE = re.compile(r"^(\*|\d+(-\d+)?)(/\d+)?$")


def _check_cron_bounds(schedule: str) -> None:
    """Le schéma valide la forme ; ici on vérifie chaque champ et ses bornes."""
    if schedule.startswith("@"):
        return
    for field, (low, high) in zip(schedule.split(" "), CRON_BOUNDS, strict=True):
        for token in field.split(","):
            if not CRON_TOKEN_RE.match(token):
                raise ManifestError(f"schedule invalide : {schedule!r} (champ {token!r})")
            if any(not low <= int(n) <= high for n in re.findall(r"\d+", token.split("/")[0])):
                raise ManifestError(
                    f"schedule invalide : {schedule!r} (valeur hors de {low}-{high})"
                )


def render(manifest: dict, *, job: str, job_type: str, image: str, commit: str,
           source: str, env: str) -> str:
    return DAG_TEMPLATE.format(
        dag_id=f"{job}-{env}",
        schedule=manifest["schedule"],
        retries=manifest["retries"],
        retry_delay=manifest["retry_delay_minutes"],
        timeout=manifest["timeout_minutes"],
        tags=["kraken", job_type, f"env:{env}", f"commit:{commit}"],
        image=image,
        environment=manifest["env"],
        source=source,
        commit=commit,
    )


def dag_path(output_dir: Path, job: str, env: str) -> Path:
    return output_dir / env / f"{job}-{env}.py"


def _check_args(args: argparse.Namespace) -> None:
    if not JOB_NAME_RE.match(args.job):
        raise ManifestError(f"nom de job invalide : {args.job!r} (minuscules, chiffres, . _ -)")
    if not IMAGE_RE.match(args.image):
        raise ManifestError(f"image non épinglée par digest : {args.image!r}")
    if not COMMIT_RE.match(args.commit):
        raise ManifestError(f"SHA de commit invalide : {args.commit!r}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", metavar="MANIFEST", type=Path,
                        help="valide le manifeste et s'arrête")
    parser.add_argument("--manifest", type=Path, default=Path("kraken.yml"))
    parser.add_argument("--job")
    parser.add_argument("--type", dest="job_type", choices=["python", "dbt", "notebook"])
    parser.add_argument("--image")
    parser.add_argument("--commit")
    parser.add_argument("--source", default="")
    parser.add_argument("--env", choices=ENVIRONMENTS, default="dev")
    parser.add_argument("--output-dir", type=Path, default=Path("dags"))
    args = parser.parse_args(argv)

    try:
        if args.check:
            load_manifest(args.check)
            print(f"OK : {args.check} est valide")
            return 0

        missing = [o for o in ("job", "job_type", "image", "commit") if not getattr(args, o)]
        if missing:
            parser.error("arguments requis : " + ", ".join(f"--{m.replace('job_type', 'type')}"
                                                            for m in missing))
        _check_args(args)
        manifest = load_manifest(args.manifest)
        content = render(manifest, job=args.job, job_type=args.job_type, image=args.image,
                         commit=args.commit, source=args.source, env=args.env)
    except ManifestError as exc:
        print(f"ERREUR : {exc}", file=sys.stderr)
        return 1

    out = dag_path(args.output_dir, args.job, args.env)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(content, encoding="utf-8")
    print(f"DAG écrit : {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
