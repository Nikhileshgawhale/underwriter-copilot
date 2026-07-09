"""
Apache Kafka — event streaming between pipeline services.

Thin JSON producer/consumer over kafka-python. Each pipeline stage publishes
its result to a topic; the next stage consumes it. This decouples the stages
so they can scale and fail independently (target-state: each runs as its own
pod on AKS).
"""
from __future__ import annotations

import json
from typing import Any, Callable, Iterator

from kafka import KafkaProducer, KafkaConsumer

from src.config import KAFKA_BOOTSTRAP

_producer: KafkaProducer | None = None


def producer() -> KafkaProducer:
    global _producer
    if _producer is None:
        _producer = KafkaProducer(
            bootstrap_servers=KAFKA_BOOTSTRAP,
            value_serializer=lambda v: json.dumps(v).encode("utf-8"),
            key_serializer=lambda k: k.encode("utf-8") if k else None,
        )
    return _producer


def publish(topic: str, key: str, value: dict[str, Any]) -> None:
    p = producer()
    p.send(topic, key=key, value=value)
    p.flush()


def consume(topic: str, group_id: str, handler: Callable[[str, dict], None],
            *, timeout_ms: int = 10000) -> None:
    """Consume messages from a topic, invoking handler(key, value) for each.
    Returns when no message arrives within timeout_ms (batch-style)."""
    consumer = KafkaConsumer(
        topic,
        bootstrap_servers=KAFKA_BOOTSTRAP,
        group_id=group_id,
        auto_offset_reset="earliest",
        enable_auto_commit=True,
        consumer_timeout_ms=timeout_ms,
        value_deserializer=lambda b: json.loads(b.decode("utf-8")),
        key_deserializer=lambda b: b.decode("utf-8") if b else None,
    )
    for msg in consumer:
        handler(msg.key, msg.value)
    consumer.close()
