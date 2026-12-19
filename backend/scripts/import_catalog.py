"""Validate and atomically upsert a UTF-8 JSON or CSV furniture feed."""

import argparse
import csv
import json
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pydantic import ValidationError  # noqa: E402

from app.catalog import Catalog, CatalogItem  # noqa: E402
from app.db import Database  # noqa: E402


def validate(path: Path) -> tuple[list[CatalogItem], list[str]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        if path.suffix.lower() == ".json":
            rows = json.load(f)
            if not isinstance(rows, list):
                raise ValueError("JSON must contain an array")
        elif path.suffix.lower() == ".csv":
            rows = list(csv.DictReader(f, strict=True))
        else:
            raise ValueError("expected .json or .csv")
    if not rows:
        raise ValueError("empty feed")

    items, errors = [], []
    for number, row in enumerate(rows, 1):
        try:
            if path.suffix.lower() == ".csv":
                for key in ("style_tags", "styleTags", "model"):
                    if key in row:
                        row[key] = json.loads(row[key])
            items.append(CatalogItem.model_validate(row))
        except ValidationError as exc:
            for err in exc.errors():
                field = ".".join(map(str, err["loc"]))
                errors.append(f"row {number} {field}: {err['msg']}")
        except (ValueError, TypeError):
            errors.append(f"row {number}: invalid JSON in model or style tags")
    return items, errors


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("feed", type=Path)
    parser.add_argument(
        "--db", type=Path, default=Path(os.getenv("DATA_DIR", ROOT / "data")) / "homebody.sqlite3"
    )
    parser.add_argument("--dry-run", action="store_true", help="Check database conflicts and roll back")
    args = parser.parse_args(argv)
    inserted = updated = 0
    try:
        items, errors = validate(args.feed)
        if not errors:
            catalog = Catalog(Database(args.db))
            inserted, updated = catalog.upsert(items, dry_run=args.dry_run)
    except (OSError, ValueError, csv.Error, sqlite3.Error) as exc:
        errors = [str(exc)]
    print(
        json.dumps(
            {"dryRun": args.dry_run, "inserted": inserted, "updated": updated, "errors": errors},
            ensure_ascii=False,
        )
    )
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
