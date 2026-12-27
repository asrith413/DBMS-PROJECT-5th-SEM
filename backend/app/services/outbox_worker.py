"""Background delivery of outbox events, so queued logs need no manual step."""

from collections.abc import Callable
import logging
import threading

from app.database.mongodb import get_security_logs_collection
from app.database.postgres import SessionLocal
from app.services.outbox_service import process_pending_outbox_events


logger = logging.getLogger("uvicorn.error")
BATCH_SIZE = 50


def deliver_waiting_events() -> None:
    while True:
        with SessionLocal() as db:
            result = process_pending_outbox_events(
                db, get_security_logs_collection(), batch_size=BATCH_SIZE
            )
        if result["processed"] < BATCH_SIZE:
            return


def start_outbox_worker(interval_seconds: float) -> Callable[[], None]:
    """Poll in a daemon thread and return a function that stops it. 0 disables it."""
    if interval_seconds <= 0:
        return lambda: None
    stopping = threading.Event()

    def run() -> None:
        while not stopping.wait(interval_seconds):
            try:
                deliver_waiting_events()
            except Exception as error:  # keep polling: PostgreSQL may be restarting
                logger.warning("Outbox delivery failed: %s", type(error).__name__)

    thread = threading.Thread(target=run, name="outbox-worker", daemon=True)
    thread.start()

    def stop() -> None:
        stopping.set()
        thread.join(timeout=5)

    return stop
