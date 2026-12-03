"""Test double for a messaging provider adapter. Records each send, or raises the error it was given."""

from app.services.channels import SendResult


class RecordingChannel:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.sent: list[tuple[str, str, str | None]] = []

    def send(self, to: str, body: str, subject: str | None) -> SendResult:
        if self.error is not None:
            raise self.error
        self.sent.append((to, body, subject))
        return SendResult(provider_message_id=f"SM{len(self.sent):032d}")
