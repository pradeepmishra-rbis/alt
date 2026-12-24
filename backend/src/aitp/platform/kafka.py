"""Kafka adapter. The rest of the code sees only envelopes."""

import logging
import threading

from confluent_kafka import Consumer as KafkaConsumer
from confluent_kafka import KafkaException, Producer
from confluent_kafka.admin import AdminClient, NewTopic

from aitp.config import get_settings
from aitp.platform.events import Envelope
from aitp.platform.messaging import Consumer, deliver, publish_batch

log = logging.getLogger("aitp.kafka")
COMMAND_TOPIC, EVENT_TOPIC, DEAD_TOPIC = "aitp.commands.v1", "aitp.events.v1", "aitp.dead-letters.v1"


def connection() -> dict[str, str | int | float | bool]:
    """Plain locally; TLS with a user name and password when AITP_KAFKA_USERNAME is set."""
    settings = get_settings()
    options: dict[str, str | int | float | bool] = {"bootstrap.servers": settings.kafka_bootstrap}
    if settings.kafka_username:
        options |= {
            "security.protocol": "SASL_SSL",
            "sasl.mechanism": "SCRAM-SHA-512",
            "sasl.username": settings.kafka_username,
            "sasl.password": settings.kafka_password,
        }
    return options


def ensure_topics() -> None:
    admin = AdminClient(connection())
    existing = admin.list_topics(timeout=10).topics
    wanted = [
        NewTopic(t, num_partitions=3, replication_factor=get_settings().kafka_replication)
        for t in (COMMAND_TOPIC, EVENT_TOPIC, DEAD_TOPIC)
        if t not in existing
    ]
    for future in admin.create_topics(wanted).values() if wanted else []:
        future.result(10)


class Relay(threading.Thread):
    def __init__(self, stop: threading.Event):
        super().__init__(name="outbox-relay", daemon=True)
        self.stop_event = stop
        self.failed: Exception | None = None
        self.producer = Producer({**connection(), "enable.idempotence": True, "linger.ms": 5})

    def _send(self, envelope: Envelope) -> None:
        self.producer.produce(
            COMMAND_TOPIC if envelope.kind == "command" else EVENT_TOPIC,
            key=str(envelope.transaction_id or envelope.aggregate_id),
            value=envelope.model_dump_json(),
            on_delivery=self._delivered,
        )

    def _delivered(self, error, _message) -> None:
        if error:
            self.failed = KafkaException(error)

    def _flush(self) -> None:
        left = self.producer.flush(10)
        error, self.failed = self.failed, None
        if error or left:
            raise error or RuntimeError(f"{left} messages not acknowledged")

    def run(self) -> None:
        while not self.stop_event.is_set():
            try:
                sent = publish_batch(self._send, self._flush)
            except Exception:  # noqa: BLE001
                log.exception("relay failed; will try again")
                self.stop_event.wait(2)
                continue
            if not sent:
                self.stop_event.wait(0.1)


class Listener(threading.Thread):
    """One Kafka consumer group per bounded context."""

    def __init__(self, consumer: Consumer, stop: threading.Event):
        super().__init__(name=consumer.name, daemon=True)
        self.consumer, self.stop_event = consumer, stop

    def run(self) -> None:
        client = KafkaConsumer(
            {
                **connection(),
                "group.id": f"aitp.{self.consumer.name}",
                "auto.offset.reset": "earliest",
                "enable.auto.commit": False,
            }
        )
        client.subscribe([COMMAND_TOPIC, EVENT_TOPIC])
        try:
            while not self.stop_event.is_set():
                message = client.poll(0.2)
                if message is None:
                    continue
                if message.error():
                    log.warning("kafka: %s", message.error())
                    continue
                try:
                    deliver(self.consumer, Envelope.model_validate_json(message.value() or b""))
                except Exception:  # noqa: BLE001
                    # The database is unreachable, so not even a dead letter can be stored. Do not commit.
                    log.exception("delivery failed; the offset stays put")
                    client.seek(_position(message))
                    self.stop_event.wait(2)
                    continue
                client.commit(message=message, asynchronous=False)
        finally:
            client.close()


def _position(message):
    from confluent_kafka import TopicPartition

    return TopicPartition(message.topic(), message.partition(), message.offset())
