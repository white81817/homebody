"""Operator commands (run from backend/ with the same environment as the API).

    python -m app.maintenance purge [--dry-run]   # retention policy (app/retention.py)
    python -m app.maintenance reencrypt           # encrypt plaintext files / rotate HOMEBODY_DATA_KEY

Only aggregate counts are printed (no project ids or file names).
"""

from __future__ import annotations

import argparse
import json
import sys
from types import SimpleNamespace

from .config import Settings
from .db import Database
from .retention import purge
from .security.audit import AuditLog
from .security.crypto import EnvelopeCipher
from .security.signing import Keys
from .storage import LocalStorage


def _state(settings: Settings) -> SimpleNamespace:
    db = Database(settings.db_path)
    storage = LocalStorage(settings.data_dir / "images", EnvelopeCipher.from_settings(settings))
    return SimpleNamespace(settings=settings, db=db, storage=storage, audit=AuditLog(db, Keys(settings)))


def main(argv: list[str] | None = None, settings: Settings | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.maintenance")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("purge", help="delete inactive projects, orphan files and old audit rows")
    p.add_argument("--dry-run", action="store_true")
    sub.add_parser("reencrypt", help="rewrite every stored file under the current HOMEBODY_DATA_KEY")
    args = parser.parse_args(argv)
    state = _state(settings or Settings())
    if args.cmd == "purge":
        print(json.dumps(purge(state, dry_run=args.dry_run).summary()))
    else:
        print(json.dumps({"rewritten": state.storage.reencrypt()}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
