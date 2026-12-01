"""Job python minimal : compte les lignes d'un CSV et écrit un résumé JSON."""

import csv
import json
import os
from pathlib import Path


def summarize(rows: list[dict]) -> dict:
    return {"rows": len(rows), "columns": sorted(rows[0]) if rows else []}


def main() -> None:
    source = os.environ.get("SOURCE_URL", "data/input.csv")
    out_dir = Path(os.environ.get("OUTPUT_DIR", "output"))
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(source, encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    out_file = out_dir / "summary.json"
    out_file.write_text(json.dumps(summarize(rows)), encoding="utf-8")
    print(f"Écrit : {out_file}")


if __name__ == "__main__":
    main()
