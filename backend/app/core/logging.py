import json
import logging
import sys
from contextlib import contextmanager
from contextvars import ContextVar, Token
from datetime import datetime, timezone
from typing import Generator


_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)
_workflow_id: ContextVar[str | None] = ContextVar("workflow_id", default=None)


class _Unset:
    __slots__ = ()


_UNSET = _Unset()


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        timestamp = datetime.fromtimestamp(record.created, tz=timezone.utc)
        payload: dict[str, object] = {
            "timestamp": timestamp.isoformat(timespec="milliseconds").replace(
                "+00:00", "Z"
            ),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": _request_id.get(),
            "workflow_id": _workflow_id.get(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


@contextmanager
def log_context(
    *,
    request_id: str | None | _Unset = _UNSET,
    workflow_id: str | None | _Unset = _UNSET,
) -> Generator[None, None, None]:
    tokens: list[tuple[ContextVar[str | None], Token[str | None]]] = []
    if not isinstance(request_id, _Unset):
        tokens.append((_request_id, _request_id.set(request_id)))
    if not isinstance(workflow_id, _Unset):
        tokens.append((_workflow_id, _workflow_id.set(workflow_id)))

    try:
        yield
    finally:
        for variable, token in reversed(tokens):
            variable.reset(token)


def setup_logging(level: int | str = logging.INFO) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=level, handlers=[handler], force=True)
