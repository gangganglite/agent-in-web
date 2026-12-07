import logging
import re
from typing import Any

from app.shared.constants import MASK as MASK

PINNED_LOGGERS = (
    "aiosqlite",
    "sqlalchemy.engine",
    "sqlalchemy.pool",
    "mcp",
    "httpx",
    "httpx2",
    "httpcore",
    "httpcore2",
)
URL_PATTERN = re.compile(r"\b[A-Za-z][A-Za-z0-9+.-]*://[^\s\"'<>]+")
USERINFO_PATTERN = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*://)[^/?#@\s]+@")
QUERY_VALUE_PATTERN = re.compile(r"([?&][^=?&#\s]+=)([^&#\s]*)")
BEARER_PATTERN = re.compile(r"\bBearer\s+\S+", re.IGNORECASE)


def mask_url(match: re.Match[str]) -> str:
    url = USERINFO_PATTERN.sub(lambda item: item.group(1) + MASK + "@", match.group(0))
    return QUERY_VALUE_PATTERN.sub(lambda item: item.group(1) + MASK, url)


def mask_log_text(message: str) -> str:
    message = URL_PATTERN.sub(mask_url, message)
    return BEARER_PATTERN.sub(f"Bearer {MASK}", message)


_TRACEBACK_FORMATTER = logging.Formatter()


def install_logging_safety() -> None:
    for name in PINNED_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)
    current = logging.getLogRecordFactory()
    if getattr(current, "_aiw_log_safety", False):
        return

    def safe_factory(*args: Any, **kwargs: Any) -> logging.LogRecord:
        record = current(*args, **kwargs)
        try:
            message = record.getMessage()
            masked = mask_log_text(message)
            if masked != message:
                record.msg = masked
                record.args = ()
            if record.exc_info and not record.exc_text:
                # Formatters reuse `exc_text` when it is already set, so the
                # traceback they print is this masked one.
                record.exc_text = mask_log_text(
                    _TRACEBACK_FORMATTER.formatException(record.exc_info)
                )
        except Exception:
            pass
        return record

    safe_factory._aiw_log_safety = True
    logging.setLogRecordFactory(safe_factory)
