"""Third-party integrations: calendars, Slack and Teams, Salesforce and HubSpot, and signed outbound webhooks.

The HTTP surface lives in app.api.v1.integrations. The rest of the package holds the provider clients,
the sealed connection store, the durable job handlers, and the event staging used by the core routes.
"""
