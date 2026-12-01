"""Local filesystem implementation of CloudStorage.

Default backend for local development and CI. Objects are stored under a base
directory on disk, mirroring the key structure of an object store.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from . import StorageObject


class LocalStorage:
    """CloudStorage backed by a local directory tree."""

    def __init__(self, base_dir: str, bucket: str) -> None:
        self._base = (Path(base_dir) / bucket).resolve()
        self._base.mkdir(parents=True, exist_ok=True)
        self._bucket = bucket

    @property
    def bucket(self) -> str:
        return self._bucket

    def _path(self, key: str) -> Path:
        # Guard against path traversal.
        resolved = (self._base / key).resolve()
        if not str(resolved).startswith(str(self._base)):
            raise ValueError(f"Key escapes base dir: {key!r}")
        return resolved

    def _to_object(self, path: Path, key: str) -> StorageObject:
        st = path.stat()
        return StorageObject(
            key=key,
            size=st.st_size,
            last_modified=datetime.fromtimestamp(st.st_mtime, tz=UTC).isoformat(),
            etag=None,
        )

    def list_objects(self, prefix: str = "") -> list[StorageObject]:
        results: list[StorageObject] = []
        search_root = self._path(prefix) if prefix else self._base
        if not search_root.exists():
            return results
        for p in search_root.rglob("*"):
            if p.is_file():
                key = str(p.relative_to(self._base))
                results.append(self._to_object(p, key))
        return results

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def head(self, key: str) -> StorageObject | None:
        p = self._path(key)
        if not p.is_file():
            return None
        return self._to_object(p, key)

    def read_bytes(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def read_text(self, key: str) -> str:
        return self._path(key).read_text(encoding="utf-8")

    def list_partitions(self, dataset: str) -> list[str]:
        dataset_dir = self._base / dataset
        if not dataset_dir.exists():
            return []
        partitions = []
        for child in dataset_dir.iterdir():
            if child.is_dir() and child.name.startswith("event_date="):
                partitions.append(child.name)
        return sorted(partitions)
