import json
import logging
from pathlib import Path

LOG_DIR = Path("logs")
LOG_FILE = LOG_DIR / "agentic_rag.jsonl"

# Fields every stdlib LogRecord has by default - anything else attached via
# logger.info(msg, extra={...}) is "ours" and gets included in the JSON line.
# "asctime" isn't present until some formatter calls formatTime() on the
# record (a side effect shared across all handlers touching that record,
# including the console handler) - exclude it explicitly to avoid a
# redundant duplicate of our own "timestamp" field.
_STANDARD_RECORD_KEYS = set(logging.LogRecord("", 0, "", 0, "", (), None).__dict__.keys()) | {"asctime"}


class JsonLineFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        # Real bug found live: every logger.exception(...) call in this
        # codebase (there are many - ingestion rollback, cleanup, raw
        # document persistence, ...) was writing only its bare message
        # here, silently dropping the traceback that would explain why -
        # confirmed by a real production failure (a document's PDF
        # failing to persist) that left nothing to diagnose in this file.
        # The console handler never had this problem (plain
        # logging.Formatter includes exc_info by default); only this
        # formatter needed the explicit opt-in.
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        for key, value in record.__dict__.items():
            if key not in _STANDARD_RECORD_KEYS:
                payload[key] = value
        return json.dumps(payload, default=str)


def setup_logging() -> None:
    LOG_DIR.mkdir(exist_ok=True)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(logging.Formatter("%(asctime)s %(name)s %(message)s"))

    file_handler = logging.FileHandler(LOG_FILE)
    file_handler.setFormatter(JsonLineFormatter())

    # Scoped to our own loggers (agentic_rag.*), not the root logger - keeps
    # uvicorn/httpx/etc. noise out of the structured log file.
    app_logger = logging.getLogger("agentic_rag")
    app_logger.setLevel(logging.INFO)
    app_logger.addHandler(console_handler)
    app_logger.addHandler(file_handler)
    app_logger.propagate = False
