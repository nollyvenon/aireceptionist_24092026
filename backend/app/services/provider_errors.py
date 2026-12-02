"""Errors raised when a workspace has not connected a provider the feature needs."""


class ProviderNotConfiguredError(Exception):
    """The provider is not connected for this workspace, or its saved secrets cannot be read."""
