import io
import logging

import boto3
from botocore.exceptions import ClientError

from ..config import get_settings

logger = logging.getLogger(__name__)


class S3Client:
    def __init__(self) -> None:
        cfg = get_settings()
        self._bucket = cfg.s3_bucket
        self._client = boto3.client(
            "s3",
            region_name=cfg.aws_region,
            aws_access_key_id=cfg.aws_access_key_id,
            aws_secret_access_key=cfg.aws_secret_access_key,
        )

    def download_bytes(self, key: str) -> bytes:
        buf = io.BytesIO()
        try:
            self._client.download_fileobj(self._bucket, key, buf)
        except ClientError as e:
            raise RuntimeError(f"S3 download failed for s3://{self._bucket}/{key}: {e}") from e
        return buf.getvalue()

    def upload_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        self._client.put_object(
            Bucket=self._bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )
        return f"s3://{self._bucket}/{key}"

    def generate_presigned_url(self, key: str, expiry_seconds: int = 3600) -> str:
        return self._client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self._bucket, "Key": key},
            ExpiresIn=expiry_seconds,
        )

    def list_prefix(self, prefix: str) -> list[str]:
        paginator = self._client.get_paginator("list_objects_v2")
        keys: list[str] = []
        for page in paginator.paginate(Bucket=self._bucket, Prefix=prefix):
            for obj in page.get("Contents", []):
                keys.append(obj["Key"])
        return keys
