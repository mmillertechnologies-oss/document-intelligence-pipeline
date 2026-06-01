import json
import logging
from dataclasses import dataclass
from typing import Any, Callable

import boto3
from botocore.exceptions import ClientError

from ..config import get_settings

logger = logging.getLogger(__name__)


@dataclass
class SQSMessage:
    message_id: str
    receipt_handle: str
    body: dict[str, Any]


class SQSConsumer:
    """Long-polling SQS consumer. Call run() to start processing loop."""

    def __init__(self) -> None:
        cfg = get_settings()
        self._queue_url = cfg.sqs_queue_url
        self._client = boto3.client(
            "sqs",
            region_name=cfg.aws_region,
            aws_access_key_id=cfg.aws_access_key_id,
            aws_secret_access_key=cfg.aws_secret_access_key,
        )

    def receive(self, max_messages: int = 10, wait_seconds: int = 20) -> list[SQSMessage]:
        try:
            response = self._client.receive_message(
                QueueUrl=self._queue_url,
                MaxNumberOfMessages=max_messages,
                WaitTimeSeconds=wait_seconds,
                MessageAttributeNames=["All"],
            )
        except ClientError as e:
            logger.error("SQS receive error: %s", e)
            return []

        messages = []
        for raw in response.get("Messages", []):
            try:
                body = json.loads(raw["Body"])
                # S3 event notifications are nested under "Records"
                if "Records" in body:
                    for record in body["Records"]:
                        messages.append(
                            SQSMessage(
                                message_id=raw["MessageId"],
                                receipt_handle=raw["ReceiptHandle"],
                                body=record,
                            )
                        )
                else:
                    messages.append(
                        SQSMessage(
                            message_id=raw["MessageId"],
                            receipt_handle=raw["ReceiptHandle"],
                            body=body,
                        )
                    )
            except json.JSONDecodeError:
                logger.warning("Non-JSON SQS message: %s", raw.get("MessageId"))
        return messages

    def delete(self, receipt_handle: str) -> None:
        self._client.delete_message(
            QueueUrl=self._queue_url,
            ReceiptHandle=receipt_handle,
        )

    def run(self, handler: Callable[[SQSMessage], None], stop_event=None) -> None:
        """Blocking poll loop. handler() is called for each message."""
        logger.info("SQS worker started on %s", self._queue_url)
        while not (stop_event and stop_event.is_set()):
            for msg in self.receive():
                try:
                    handler(msg)
                    self.delete(msg.receipt_handle)
                except Exception as e:
                    logger.error("Handler failed for %s: %s", msg.message_id, e)
                    # Leave message in queue — it will become visible again after visibility timeout
