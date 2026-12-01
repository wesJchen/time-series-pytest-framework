"""Azure Blob Storage implementation of CloudStorage.

Requires the ``azure`` extra: ``uv sync --extra azure`` (or ``uv pip install azure-storage-blob``).
"""

from __future__ import annotations

from . import StorageObject


def _client(connection_string: str | None, account_name: str | None, account_key: str | None):
    from azure.storage.blob import BlobServiceClient  # lazy import

    if connection_string:
        return BlobServiceClient.from_connection_string(connection_string)
    if account_name and account_key:
        return BlobServiceClient(
            account_url=f"https://{account_name}.blob.core.windows.net",
            credential=account_key,
        )
    raise ValueError("Azure backend requires AZURE_STORAGE_CONNECTION_STRING or account name+key.")


class AzureStorage:
    """CloudStorage backed by Azure Blob Storage (container = bucket)."""

    def __init__(
        self,
        container: str,
        connection_string: str | None = None,
        account_name: str | None = None,
        account_key: str | None = None,
    ) -> None:
        self._container_name = container
        self._service = _client(connection_string, account_name, account_key)
        self._container = self._service.get_container_client(container)

    @property
    def bucket(self) -> str:
        return self._container_name

    def list_objects(self, prefix: str = "") -> list[StorageObject]:
        results: list[StorageObject] = []
        for blob in self._container.list_blobs(name_starts_with=prefix):
            results.append(
                StorageObject(
                    key=blob.name,
                    size=blob.size,
                    last_modified=blob.last_modified.isoformat() if blob.last_modified else "",
                    etag=blob.etag,
                )
            )
        return results

    def exists(self, key: str) -> bool:
        return self._container.get_blob_client(key).exists()

    def head(self, key: str) -> StorageObject | None:
        client = self._container.get_blob_client(key)
        if not client.exists():
            return None
        props = client.get_blob_properties()
        return StorageObject(
            key=key,
            size=props.size,
            last_modified=props.last_modified.isoformat() if props.last_modified else "",
            etag=props.etag,
        )

    def read_bytes(self, key: str) -> bytes:
        return self._container.get_blob_client(key).download_blob().readall()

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
