"""Background process: outbox relay, one listener per context, timers, batch files and reconciliation."""

import logging
import signal
import threading
import time
from collections.abc import Callable

from prometheus_client import start_http_server

from aitp import readmodels
from aitp.config import get_settings
from aitp.contexts.reconciliation import service as reconciliation
from aitp.contexts.transaction import service as transaction
from aitp.partner import batch
from aitp.partner.sponsor import get_sponsor
from aitp.platform import telemetry
from aitp.platform.db import session_scope
from aitp.platform.kafka import Listener, Relay, ensure_topics
from aitp.workflow import CONSUMERS

log = logging.getLogger("aitp.worker")


def check_deadlines() -> None:
    with session_scope() as session:
        transaction.run_deadlines(session)


def pull_statement() -> int:
    records = [reconciliation.StatementRecord.model_validate(r) for r in get_sponsor().statement()]
    with session_scope() as session:
        return reconciliation.ingest(session, records, "API")


def reconcile() -> None:
    pull_statement()
    with session_scope() as session:
        reconciliation.run(session)
    telemetry.RECONCILED_AT.set_to_current_time()


def measure() -> None:
    """Publish backlog sizes for the alert rules."""
    with session_scope() as session:
        health = readmodels.operations(session)
        telemetry.OPEN_BREAKS.set(reconciliation.count_open(session))
    telemetry.OUTBOX_WAITING.set(health["outbox_waiting"])
    telemetry.OUTBOX_OLDEST.set(health["oldest_waiting_seconds"])
    telemetry.DEAD_LETTERS.set(health["dead_letters_open"])


def every(seconds: float, task: Callable[[], object], stop: threading.Event) -> threading.Thread:
    def loop() -> None:
        while not stop.wait(seconds):
            try:
                task()
            except Exception:
                log.exception("scheduled task %s failed; will run again", task.__name__)

    thread = threading.Thread(target=loop, name=task.__name__, daemon=True)
    thread.start()
    return thread


def main() -> None:
    telemetry.setup("aitp-worker")
    stop = threading.Event()
    for name in (signal.SIGTERM, signal.SIGINT):
        signal.signal(name, lambda *_: stop.set())
    for attempt in range(30):
        try:
            ensure_topics()
            break
        except Exception as error:
            log.warning("waiting for the event stream: %s", error)
            if attempt == 29:
                raise
            time.sleep(2)
    start_http_server(9100)
    threads: list[threading.Thread] = [Relay(stop), *(Listener(c, stop) for c in CONSUMERS)]
    for t in threads:
        t.start()
    every(5, check_deadlines, stop)
    every(5, batch.sweep, stop)
    every(10, measure, stop)
    every(get_settings().reconcile_every_seconds, reconcile, stop)
    log.info("worker ready")
    while not stop.wait(1):
        dead = [t.name for t in threads if not t.is_alive()]
        if dead:
            log.error("threads stopped: %s; exiting so the supervisor restarts the worker", dead)
            raise SystemExit(1)
    for t in threads:
        t.join(10)


if __name__ == "__main__":
    main()
