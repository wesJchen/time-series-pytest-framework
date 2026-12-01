"""AWS S3 implementation of CloudStorage.

Requires the ``s3`` extra: ``uv sync --extra s3`` (or ``uv pip install boto3``).
"""

from __future__ import annotations

from . import StorageObject


def _client(region: str, endpoint_url: str | None):
    import boto3  # lazy import so base install doesn't require boto3

    return boto3.client("s3", region_name=region, endpoint_url=endpoint_url)


class S3Storage:
    """CloudStorage backed by AWS S3 (or S3-compatible stores like MinIO)."""

    def __init__(self, bucket: str, region: str = "us-east-1", endpoint_url: str | None = None) -> None:
        self._bucket = bucket
        self._s3 = _client(region, endpoint_url)

    @property
    def bucket(self) -> str:
        return self._bucket

    def list_objects(self, prefix: str = "") -> list[StorageObject]:
        paginator = self._s3.get_paginator("list_objects_v2")
        results: list[StorageObject] = []
        for page in paginator.paginate(Bucket=self._bucket, Prefix=prefix):
            for obj in page.get("Contents", []):
                results.append(
                    StorageObject(
                        key=obj["Key"],
                        size=obj["Size"],
                        last_modified=obj["LastModified"].isoformat(),
                        etag=obj.get("ETag"),
                    )
                )
        return results

    def exists(self, key: str) -> bool:
        try:
            self._s3.head_object(Bucket=self._bucket, Key=key)
            return True
        except Exception:
            return False

    def head(self, key: str) -> StorageObject | None:
        try:
            resp = self._s3.head_object(Bucket=self._bucket, Key=key)
        except Exception:
            return None
        return StorageObject(
            key=key,
            size=resp["ContentLength"],
            last_modified=resp["LastModified"].isoformat(),
            etag=resp.get("ETag"),
        )

    def read_bytes(self, key: str) -> bytes:
        return self._s3.get_object(Bucket=self._bucket, Key=key)["Body"].read()

    def read_text(self, key: str) -> str:
        return self.read_bytes(key).decode("utf-8")

    def list_partitions(self, dataset: str) -> list[str]:
        prefix = f"{dataset}/"
        partitions: set[str] = set()
        for obj in self.list_objects(prefix=prefix):
            # key like "events/event_date=2024-01-01/part-000.parquet"
            parts = obj.key.split("/")
            for p in parts:
                if p.startswith("event_date="):
                    partitions.add(p)
        return sorted(partitions)
