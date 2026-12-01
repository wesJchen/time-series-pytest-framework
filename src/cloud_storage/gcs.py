"""Google Cloud Storage implementation of CloudStorage.

Requires the ``gcs`` extra: ``uv sync --extra gcs`` (or ``uv pip install google-cloud-storage``).
"""

from __future__ import annotations

from . import StorageObject


def _client(project: str | None):
    from google.cloud import storage  # lazy import

    return storage.Client(project=project)


class GCSStorage:
    """CloudStorage backed by Google Cloud Storage."""

    def __init__(self, bucket: str, project: str | None = None) -> None:
        self._bucket_name = bucket
        self._client = _client(project)
        self._bucket = self._client.bucket(bucket)

    @property
    def bucket(self) -> str:
        return self._bucket_name

    def list_objects(self, prefix: str = "") -> list[StorageObject]:
        results: list[StorageObject] = []
        for blob in self._client.list_blobs(self._bucket_name, prefix=prefix):
            results.append(
                StorageObject(
                    key=blob.name,
                    size=blob.size or 0,
                    last_modified=blob.updated.isoformat() if blob.updated else "",
                    etag=blob.etag,
                )
            )
        return results

    def exists(self, key: str) -> bool:
        return self._bucket.blob(key).exists()

    def head(self, key: str) -> StorageObject | None:
        blob = self._bucket.blob(key)
        if not blob.exists():
            return None
        blob.reload()
        return StorageObject(
            key=key,
            size=blob.size or 0,
            last_modified=blob.updated.isoformat() if blob.updated else "",
            etag=blob.etag,
        )

    def read_bytes(self, key: str) -> bytes:
        return self._bucket.blob(key).download_as_bytes()

    def read_text(self, key: str) -> str:
        return self.read_bytes(key).decode("utf-8")

    def list_partitions(self, dataset: str) -> list[str]:
        prefix = f"{dataset}/"
        partitions: set[str] = set()
        for obj in self.list_objects(prefix=prefix):
            for p in obj.key.split("/"):
                if p.startswith("event_date="):
                    partitions.add(p)
        return sorted(partitions)
