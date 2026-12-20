"""Content-addressed document storage.

Files are written under ``<root>/<organization>/<sha256[:2]>/<sha256><ext>``. The
path is derived from the content, so writing the same bytes twice is idempotent
and a stored file can always be verified against the hash in the database.

Writes are atomic: the bytes go to a temporary file in the same directory and are
renamed into place, so a crash mid-write cannot leave a truncated document that
later looks valid.
"""

from __future__ import annotations

import os
import shutil
import uuid
from pathlib import Path

from app.core.logging import get_logger

logger = get_logger(__name__)


class DocumentStorage:
    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)

    def key_for(self, organization_id: uuid.UUID, sha256: str, extension: str) -> str:
        return f"{organization_id}/{sha256[:2]}/{sha256}{extension}"

    def path_for(self, key: str) -> Path:
        # Reject any key that would escape the storage root.
        candidate = (self.root / key).resolve()
        root = self.root.resolve()
        if root not in candidate.parents and candidate != root:
            raise ValueError("storage key escapes the storage root")
        return candidate

    def save(self, key: str, data: bytes) -> Path:
        destination = self.path_for(key)
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_suffix(destination.suffix + ".part")
        temporary.write_bytes(data)
        os.replace(temporary, destination)
        return destination

    def read(self, key: str) -> bytes:
        return self.path_for(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self.path_for(key).exists()

    def delete(self, key: str) -> bool:
        """Remove the file and any now-empty parent directories."""
        path = self.path_for(key)
        existed = path.exists()
        path.unlink(missing_ok=True)
        for parent in (path.parent, path.parent.parent):
            try:
                parent.rmdir()  # only succeeds when empty
            except OSError:
                break
        return existed

    def clear(self) -> None:
        if self.root.exists():
            shutil.rmtree(self.root)
