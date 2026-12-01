"""Cloud storage abstraction layer.

Provides a provider-agnostic interface for validating the raw landing zone
across S3, GCS, Azure Blob, or a local filesystem (useful for CI / local dev).

Select the backend via the ``CLOUD_STORAGE_BACKEND`` env var
(``local`` | ``s3`` | ``gcs`` | ``azure``) and instantiate with :func:`get_storage`.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from dotenv import load_dotenv

load_dotenv(override=True)


@dataclass(frozen=True)
class StorageObject:
    """Metadata about a single object in the landing zone."""

    key: str
    size: int
    last_modified: str
    etag: str | None = None


@runtime_checkable
class CloudStorage(Protocol):
    """Provider-agnostic interface for object storage operations used by tests."""

    @property
    def bucket(self) -> str:
        """Bucket / container / base directory name."""
        ...

    def list_objects(self, prefix: str = "") -> list[StorageObject]:
        """List all objects under ``prefix`` (recursive)."""
        ...

    def exists(self, key: str) -> bool:
        """Return True if an object exists at ``key``."""
        ...

    def head(self, key: str) -> StorageObject | None:
        """Return metadata for ``key`` or None if it does not exist."""
        ...

    def read_bytes(self, key: str) -> bytes:
        """Read the full object body as bytes."""
        ...

    def read_text(self, key: str) -> str:
        """Read the full object body as UTF-8 text."""
        ...

    def list_partitions(self, dataset: str) -> list[str]:
        """List partition directory names for a dataset, e.g. ['event_date=2024-01-01', ...]."""
        ...


def get_storage() -> CloudStorage:
    """Factory: return a CloudStorage implementation based on env config."""
    backend = os.getenv("CLOUD_STORAGE_BACKEND", "local").lower().strip()
    bucket = os.getenv("CLOUD_STORAGE_BUCKET", "raw-lake")

    if backend == "local":
        from .local import LocalStorage

        base_dir = os.getenv("CLOUD_STORAGE_LOCAL_DIR", "data/raw_lake")
        return LocalStorage(base_dir=base_dir, bucket=bucket)
    if backend == "s3":
        from .s3 import S3Storage

        return S3Storage(
            bucket=bucket,
            region=os.getenv("AWS_REGION", "us-east-1"),
            endpoint_url=os.getenv("AWS_ENDPOINT_URL") or None,
        )
    if backend == "gcs":
        from .gcs import GCSStorage

        return GCSStorage(
            bucket=bucket,
            project=os.getenv("GCS_PROJECT_ID") or None,
        )
    if backend == "azure":
        from .azure import AzureStorage

        return AzureStorage(
            container=bucket,
            connection_string=os.getenv("AZURE_STORAGE_CONNECTION_STRING") or None,
            account_name=os.getenv("AZURE_STORAGE_ACCOUNT_NAME") or None,
            account_key=os.getenv("AZURE_STORAGE_ACCOUNT_KEY") or None,
        )
    raise ValueError(f"Unknown CLOUD_STORAGE_BACKEND={backend!r}. Use local|s3|gcs|azure.")
