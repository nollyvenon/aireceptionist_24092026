"""Errors raised by outbound messaging providers (SMS, WhatsApp, email)."""


class ProviderNotConfiguredError(RuntimeError):
    """The messaging provider's credentials are missing, so nothing was sent."""


class ProviderSendError(RuntimeError):
    """The messaging provider rejected or failed to accept the message."""
