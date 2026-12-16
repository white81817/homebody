"""Local file storage with atomic writes. Paths are generated server-side only."""

from __future__ import annotations

import os
import re
import shutil
import tempfile
from pathlib import Path

_SAFE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, project_id: str, name: str) -> Path:
        if not _SAFE.match(project_id) or not re.match(r"^[A-Za-z0-9_-]{1,64}\.[a-z]{2,5}$", name):
            raise ValueError("unsafe storage key")
        return self.root / project_id / name

    def put(self, project_id: str, name: str, data: bytes) -> None:
        path = self._path(project_id, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def get(self, project_id: str, name: str) -> bytes:
        return self._path(project_id, name).read_bytes()

    def delete(self, project_id: str, name: str) -> None:
        self._path(project_id, name).unlink(missing_ok=True)

    def delete_project(self, project_id: str) -> None:
        if not _SAFE.match(project_id):
            raise ValueError("unsafe storage key")
        shutil.rmtree(self.root / project_id, ignore_errors=True)

    def writable(self) -> bool:
        try:
            fd, tmp = tempfile.mkstemp(dir=self.root, prefix=".probe-")
            os.close(fd)
            os.unlink(tmp)
            return True
        except OSError:
            return False
