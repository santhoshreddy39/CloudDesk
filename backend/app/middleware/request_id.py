import re
from uuid import uuid4

from app.core.logging import log_context
from starlette.types import ASGIApp, Message, Receive, Scope, Send

REQUEST_ID_HEADER = b"x-request-id"
_REQUEST_ID_PATTERN = re.compile(r"[A-Za-z0-9._:-]{1,128}\Z")


def _request_id(headers: list[tuple[bytes, bytes]]) -> str:
    values = [
        value for name, value in headers if name.lower() == REQUEST_ID_HEADER
    ]
    if len(values) == 1:
        try:
            candidate = values[0].decode("ascii")
        except UnicodeDecodeError:
            candidate = ""
        if _REQUEST_ID_PATTERN.fullmatch(candidate):
            return candidate
    return str(uuid4())


class RequestIdMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = _request_id(scope.get("headers", []))
        scope.setdefault("state", {})["request_id"] = request_id
        with log_context(request_id=request_id):

            async def send_with_request_id(message: Message) -> None:
                if message["type"] == "http.response.start":
                    response_headers = [
                        (name, value)
                        for name, value in message.get("headers", [])
                        if name.lower() != REQUEST_ID_HEADER
                    ]
                    response_headers.append(
                        (REQUEST_ID_HEADER, request_id.encode("ascii"))
                    )
                    message = {**message, "headers": response_headers}
                await send(message)

            await self.app(scope, receive, send_with_request_id)
