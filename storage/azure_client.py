"""
Azure Blob Storage client — handles Bronze / Silver / Gold layer operations.

All network-touching methods are decorated with @retry_azure so transient
failures (throttles, 5xx, connection drops) are retried with exponential
backoff before propagating. Auth errors and 404s short-circuit immediately.
"""

import os
import io
import logging
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv
from azure.storage.blob import BlobServiceClient

from core.retry import retry_azure

load_dotenv()

logger = logging.getLogger(__name__)

CONTAINER_NAME = os.getenv("AZURE_CONTAINER_NAME", "finance-pipeline")
CONNECTION_STRING = os.getenv("AZURE_STORAGE_CONNECTION_STRING", "")


class AzureStorageClient:
    def __init__(self):
        if not CONNECTION_STRING:
            raise EnvironmentError(
                "AZURE_STORAGE_CONNECTION_STRING is not set in your .env file."
            )
        self.client = BlobServiceClient.from_connection_string(CONNECTION_STRING)
        self._ensure_container()

    def _ensure_container(self):
        """Create container if it doesn't exist."""
        container = self.client.get_container_client(CONTAINER_NAME)
        if not container.exists():
            container.create_container()
            logger.info(f"Created Azure container: {CONTAINER_NAME}")

    # ------------------------------------------------------------------ #
    #  UPLOAD                                                              #
    # ------------------------------------------------------------------ #

    @retry_azure
    def upload_pdf(self, local_path: str, bank_name: str, statement_date: str) -> str:
        """
        Upload a raw PDF to Bronze layer.
        Path format: bronze/<YYYY-MM>/<bank_name>/<filename>
        Returns the blob path.
        """
        filename = Path(local_path).name
        blob_path = f"bronze/{statement_date}/{bank_name}/{filename}"
        self._upload_file(local_path, blob_path)
        logger.info(f"Uploaded PDF to Bronze: {blob_path}")
        return blob_path

    @retry_azure
    def upload_dataframe(self, df, layer: str, filename: str) -> str:
        """
        Upload a pandas DataFrame as CSV to Silver or Gold layer.
        Returns the blob path.
        """
        import pandas as pd
        blob_path = f"{layer}/{filename}"
        csv_buffer = io.StringIO()
        df.to_csv(csv_buffer, index=False)
        csv_bytes = csv_buffer.getvalue().encode("utf-8")
        blob_client = self.client.get_blob_client(
            container=CONTAINER_NAME, blob=blob_path
        )
        blob_client.upload_blob(csv_bytes, overwrite=True)
        logger.info(f"Uploaded DataFrame to {layer.upper()}: {blob_path}")
        return blob_path

    @retry_azure
    def upload_bytes(self, blob_path: str, data: bytes) -> str:
        """
        Upload raw bytes to an arbitrary blob path (used for async-ingestion
        staging, e.g. inbox/<user>/<job>.pdf). Returns the blob path.
        """
        blob_client = self.client.get_blob_client(
            container=CONTAINER_NAME, blob=blob_path
        )
        blob_client.upload_blob(data, overwrite=True)
        logger.info(f"Uploaded bytes to: {blob_path}")
        return blob_path

    # ------------------------------------------------------------------ #
    #  DOWNLOAD                                                            #
    # ------------------------------------------------------------------ #

    @retry_azure
    def download_blob_as_bytes(self, blob_path: str) -> bytes:
        """Download any blob and return raw bytes."""
        blob_client = self.client.get_blob_client(
            container=CONTAINER_NAME, blob=blob_path
        )
        return blob_client.download_blob().readall()

    def download_to_file(self, blob_path: str, local_path: str) -> str:
        """Download a blob to a local file path (used by the ingest worker).

        Delegates to the already-@retry_azure download_blob_as_bytes, then writes
        the bytes locally (a non-network op that needs no retry).
        """
        data = self.download_blob_as_bytes(blob_path)
        with open(local_path, "wb") as f:
            f.write(data)
        return local_path

    def download_gold_to_local(self, local_dir: str = "./data/gold") -> list:
        """
        Download all Gold layer CSVs to local directory.
        Returns list of local file paths (used by Streamlit).
        """
        import pandas as pd

        Path(local_dir).mkdir(parents=True, exist_ok=True)
        container = self.client.get_container_client(CONTAINER_NAME)
        downloaded = []

        for blob in container.list_blobs(name_starts_with="gold/"):
            filename = Path(blob.name).name
            local_path = os.path.join(local_dir, filename)
            data = self.download_blob_as_bytes(blob.name)
            with open(local_path, "wb") as f:
                f.write(data)
            downloaded.append(local_path)
            logger.info(f"Synced Gold file locally: {local_path}")

        return downloaded

    # ------------------------------------------------------------------ #
    #  HELPERS                                                             #
    # ------------------------------------------------------------------ #

    def _upload_file(self, local_path: str, blob_path: str):
        blob_client = self.client.get_blob_client(
            container=CONTAINER_NAME, blob=blob_path
        )
        with open(local_path, "rb") as f:
            blob_client.upload_blob(f, overwrite=True)

    @retry_azure
    def delete_blob(self, layer: str, filename: str) -> None:
        """Delete a blob from a given layer (bronze/silver/gold)."""
        blob_path = f"{layer}/{filename}"
        blob_client = self.client.get_blob_client(
            container=CONTAINER_NAME, blob=blob_path
        )
        blob_client.delete_blob(delete_snapshots="include")
        logger.info(f"Deleted blob: {blob_path}")

    @retry_azure
    def delete_blob_by_path(self, blob_path: str) -> None:
        """Delete a blob by its full path."""
        blob_client = self.client.get_blob_client(
            container=CONTAINER_NAME, blob=blob_path
        )
        blob_client.delete_blob(delete_snapshots="include")
        logger.info(f"Deleted blob: {blob_path}")

    def list_blobs(self, prefix: str) -> list:
        container = self.client.get_container_client(CONTAINER_NAME)
        return [b.name for b in container.list_blobs(name_starts_with=prefix)]
