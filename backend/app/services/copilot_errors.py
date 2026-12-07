"""Refusals and failures of a copilot action. Each message is safe to show to staff."""


class CopilotError(Exception):
    """Base class. The router maps each subclass to one HTTP status."""


class CopilotNotFound(CopilotError):
    """The record does not exist in this workspace."""


class CopilotNothingToSend(CopilotError):
    """The record has no content the copilot can work from."""


class CopilotLimitReached(CopilotError):
    """The workspace has used its copilot calls for the day."""

    def __init__(self, daily_limit: int) -> None:
        super().__init__(
            f"The copilot daily limit of {daily_limit} calls has been reached. Try again tomorrow, "
            "or ask an owner or manager to raise the limit."
        )
        self.daily_limit = daily_limit


class CopilotUnavailable(CopilotError):
    """The workspace has not connected OpenAI, so nothing is sent."""


class CopilotProviderError(CopilotError):
    """The provider failed, or its reply could not be used."""
