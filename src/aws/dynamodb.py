import logging
from datetime import datetime, timezone
from typing import Any, Optional

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from ..config import get_settings

logger = logging.getLogger(__name__)


class DynamoDBStore:
    def __init__(self) -> None:
        cfg = get_settings()
        self._table_name = cfg.dynamodb_table
        resource = boto3.resource(
            "dynamodb",
            region_name=cfg.aws_region,
            aws_access_key_id=cfg.aws_access_key_id,
            aws_secret_access_key=cfg.aws_secret_access_key,
        )
        self._table = resource.Table(self._table_name)

    def put_document_metadata(self, metadata: dict[str, Any]) -> None:
        item = {
            **metadata,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        # DynamoDB doesn't accept Python float — convert to Decimal
        item = _sanitize(item)
        try:
            self._table.put_item(Item=item)
        except ClientError as e:
            raise RuntimeError(f"DynamoDB put failed: {e}") from e

    def get_document(self, document_id: str) -> Optional[dict[str, Any]]:
        try:
            response = self._table.get_item(Key={"document_id": document_id})
        except ClientError as e:
            raise RuntimeError(f"DynamoDB get failed: {e}") from e
        return response.get("Item")

    def list_documents(
        self,
        document_type: Optional[str] = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        if document_type:
            response = self._table.query(
                IndexName="document_type-index",
                KeyConditionExpression=Key("document_type").eq(document_type),
                Limit=limit,
            )
        else:
            response = self._table.scan(Limit=limit)
        return response.get("Items", [])


def _sanitize(obj: Any) -> Any:
    """Recursively convert float → Decimal for DynamoDB compatibility."""
    from decimal import Decimal

    if isinstance(obj, float):
        return Decimal(str(obj))
    if isinstance(obj, dict):
        return {k: _sanitize(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize(v) for v in obj]
    return obj
