"""Local file storage with atomic writes. Paths are generated server-side only
(never from user-supplied names). With ``HOMEBODY_DATA_KEY`` every file is
envelope-encrypted (:mod:`app.security.crypto`); plaintext files written before
the key was configured stay readable until ``python -m app.maintenance reencrypt``.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path

from .security.crypto import EnvelopeCipher, is_encrypted

log = logging.getLogger(__name__)
_SAFE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}\.[a-z]{2,5}$")


class LocalStorage:
    def __init__(self, root: Path, cipher: EnvelopeCipher | None = None):
        self.root = root
        self.cipher = cipher
        self.root.mkdir(parents=True, exist_ok=True)
        os.chmod(self.root, 0o700)

    def _path(self, project_id: str, name: str) -> Path:
        if not _SAFE.match(project_id) or not _NAME.match(name):
            raise ValueError("unsafe storage key")
        return self.root / project_id / name

    @staticmethod
    def _aad(project_id: str, name: str) -> bytes:
        return f"{project_id}/{name}".encode()

    def put(self, project_id: str, name: str, data: bytes) -> None:
        path = self._path(project_id, name)
        if self.cipher is not None:
            data = self.cipher.encrypt(data, self._aad(project_id, name))
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")  # mode 0600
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
        blob = self._path(project_id, name).read_bytes()
        if is_encrypted(blob):
            if self.cipher is None:
                raise RuntimeError("encrypted file but HOMEBODY_DATA_KEY is not configured")
            return self.cipher.decrypt(blob, self._aad(project_id, name))
        return blob  # legacy plaintext (written before a data key was configured)

    def exists(self, project_id: str, name: str) -> bool:
        return self._path(project_id, name).is_file()

    def delete(self, project_id: str, name: str) -> None:
        self._path(project_id, name).unlink(missing_ok=True)

    def delete_project(self, project_id: str) -> None:
        if not _SAFE.match(project_id):
            raise ValueError("unsafe storage key")
        shutil.rmtree(self.root / project_id, ignore_errors=True)

    def project_ids(self) -> list[str]:
        return sorted(p.name for p in self.root.iterdir() if p.is_dir() and _SAFE.match(p.name))

    def files(self) -> Iterator[tuple[str, str]]:
        for pid in self.project_ids():
            for f in sorted((self.root / pid).iterdir()):
                if f.is_file() and _NAME.match(f.name):
                    yield pid, f.name

    def reencrypt(self) -> int:
        """Rewrite every file under the current data key (rotation / first-time encryption)."""
        if self.cipher is None:
            raise RuntimeError("HOMEBODY_DATA_KEY is not configured")
        changed = 0
        for pid, name in self.files():
            blob = self._path(pid, name).read_bytes()
            if self.cipher.needs_rewrap(blob):
                self.put(pid, name, self.get(pid, name))
                changed += 1
        return changed

    def writable(self) -> bool:
        try:
            fd, tmp = tempfile.mkstemp(dir=self.root, prefix=".probe-")
            os.close(fd)
            os.unlink(tmp)
            return True
        except OSError:
            return False
