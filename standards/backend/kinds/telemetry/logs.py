import json
import logging
import sys
from dataclasses import fields
from datetime import datetime, timezone

from app.core.context import Context, current

FIELDS = tuple(f.name for f in fields(Context))


class ContextFilter(logging.Filter):
    """Her satıra istek ve iş bağlamını ekler (core.context): canlıda bir hata isteğe ve işe bağlanır."""

    def filter(self, record: logging.LogRecord) -> bool:
        ctx = current()
        for name in FIELDS:
            setattr(record, name, getattr(ctx, name))
        return True


class JsonFormatter(logging.Formatter):
    """Satır başına bir JSON: zaman (UTC, Z), düzey, kaydedici, ileti, bağlam; istisnada iz."""

    def format(self, record: logging.LogRecord) -> str:
        line = {"time": datetime.fromtimestamp(record.created, timezone.utc).isoformat().replace("+00:00", "Z"),   # core.clock.to_iso biçimi
                "level": record.levelname, "logger": record.name, "message": record.getMessage()}
        line.update({name: getattr(record, name) for name in FIELDS if getattr(record, name, None)})
        if record.exc_info:
            line["error"] = self.formatException(record.exc_info)
        return json.dumps(line, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(ContextFilter())
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level.upper())
