"""Contact adapters for Salesforce and HubSpot. Each one speaks one provider's REST API for contacts only.

An adapter returns plain values, so the sync engine never depends on a provider's field names or
response shapes. Salesforce and HubSpot both report modification times in UTC. Those are parsed here
into naive UTC datetimes, which is how the models store time.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol
from urllib.parse import quote

from app.services.integrations.transport import IntegrationError, send

SALESFORCE_API_VERSION = "v62.0"
SALESFORCE_FIELDS = "Id, Email, FirstName, LastName, Phone, Title, LastModifiedDate"
HUBSPOT_BASE_URL = "https://api.hubapi.com"
HUBSPOT_PROPERTIES = [
    "email",
    "firstname",
    "lastname",
    "phone",
    "jobtitle",
    "lastmodifieddate",
]
HUBSPOT_PAGE_SIZE = 100
JSON_HEADERS = {"Accept": "application/json", "Content-Type": "application/json"}


@dataclass(frozen=True)
class ContactFields:
    email: str | None
    first_name: str | None
    last_name: str | None
    phone: str | None
    job_title: str | None


@dataclass(frozen=True)
class RemoteContact:
    remote_id: str
    modified_at: datetime
    fields: ContactFields


class CrmAdapter(Protocol):
    async def find_by_email(self, email: str) -> RemoteContact | None:
        ...

    async def create(self, fields: ContactFields) -> str:
        ...

    async def update(self, remote_id: str, fields: ContactFields) -> None:
        ...

    async def modified_since(
        self, since: datetime, cursor: str | None
    ) -> tuple[list[RemoteContact], str | None]:
        ...


def parse_utc(value: str) -> datetime:
    """A provider timestamp as a naive UTC datetime. Accepts a Z suffix or a +0000 style offset."""
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    elif len(text) >= 5 and text[-5] in "+-" and text[-4:].isdigit():
        text = f"{text[:-2]}:{text[-2:]}"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).replace(tzinfo=None)


def soql_string(value: str) -> str:
    """A SOQL string literal. Backslashes and quotes in the value are escaped, so it cannot end the literal early."""
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _bearer(access_token: str) -> dict[str, str]:
    return {**JSON_HEADERS, "Authorization": f"Bearer {access_token}"}


def _text(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _as_error(message: str) -> IntegrationError:
    return IntegrationError(message, retryable=False)


class SalesforceAdapter:
    def __init__(self, access_token: str, instance_url: str) -> None:
        self._headers = _bearer(access_token)
        self._instance = instance_url.rstrip("/")
        self._base = f"{self._instance}/services/data/{SALESFORCE_API_VERSION}"

    def _record(self, record: dict) -> RemoteContact:
        modified = record.get("LastModifiedDate")
        if not isinstance(modified, str):
            raise _as_error(
                "Salesforce returned a contact without a modification time."
            )
        return RemoteContact(
            remote_id=str(record.get("Id", "")),
            modified_at=parse_utc(modified),
            fields=ContactFields(
                email=_text(record.get("Email")),
                first_name=_text(record.get("FirstName")),
                last_name=_text(record.get("LastName")),
                phone=_text(record.get("Phone")),
                job_title=_text(record.get("Title")),
            ),
        )

    @staticmethod
    def _body(fields: ContactFields) -> dict[str, str]:
        values = {
            "Email": fields.email,
            "FirstName": fields.first_name,
            "LastName": fields.last_name,
            "Phone": fields.phone,
            "Title": fields.job_title,
        }
        return {key: value for key, value in values.items() if value}

    async def find_by_email(self, email: str) -> RemoteContact | None:
        soql = f"SELECT {SALESFORCE_FIELDS} FROM Contact WHERE Email = {soql_string(email)} LIMIT 1"
        response = await send(
            "GET",
            f"{self._base}/query",
            expected=(200,),
            headers=self._headers,
            params={"q": soql},
        )
        records = response.json().get("records", [])
        return self._record(records[0]) if records else None

    async def create(self, fields: ContactFields) -> str:
        response = await send(
            "POST",
            f"{self._base}/sobjects/Contact/",
            expected=(201,),
            headers=self._headers,
            json_body=self._body(fields),
        )
        remote_id = response.json().get("id")
        if not isinstance(remote_id, str) or not remote_id:
            raise _as_error("Salesforce did not return an ID for the new contact.")
        return remote_id

    async def update(self, remote_id: str, fields: ContactFields) -> None:
        await send(
            "PATCH",
            f"{self._base}/sobjects/Contact/{quote(remote_id, safe='')}",
            expected=(204,),
            headers=self._headers,
            json_body=self._body(fields),
        )

    async def modified_since(
        self, since: datetime, cursor: str | None
    ) -> tuple[list[RemoteContact], str | None]:
        if cursor:
            # nextRecordsUrl is a path on the instance, such as /services/data/v62.0/query/01g...-2000.
            response = await send(
                "GET",
                f"{self._instance}{cursor}",
                expected=(200,),
                headers=self._headers,
            )
        else:
            soql = (
                f"SELECT {SALESFORCE_FIELDS} FROM Contact "
                f"WHERE LastModifiedDate >= {since.strftime('%Y-%m-%dT%H:%M:%SZ')} "
                "ORDER BY LastModifiedDate ASC"
            )
            response = await send(
                "GET",
                f"{self._base}/query",
                expected=(200,),
                headers=self._headers,
                params={"q": soql},
            )
        body = response.json()
        contacts = [self._record(record) for record in body.get("records", [])]
        next_cursor = None if body.get("done", True) else body.get("nextRecordsUrl")
        return contacts, next_cursor


class HubSpotAdapter:
    def __init__(self, access_token: str) -> None:
        self._headers = _bearer(access_token)

    @staticmethod
    def _record(record: dict) -> RemoteContact:
        properties = record.get("properties") or {}
        modified = properties.get("lastmodifieddate") or record.get("updatedAt")
        if not isinstance(modified, str):
            raise _as_error("HubSpot returned a contact without a modification time.")
        return RemoteContact(
            remote_id=str(record.get("id", "")),
            modified_at=parse_utc(modified),
            fields=ContactFields(
                email=_text(properties.get("email")),
                first_name=_text(properties.get("firstname")),
                last_name=_text(properties.get("lastname")),
                phone=_text(properties.get("phone")),
                job_title=_text(properties.get("jobtitle")),
            ),
        )

    @staticmethod
    def _properties(fields: ContactFields) -> dict[str, str]:
        values = {
            "email": fields.email,
            "firstname": fields.first_name,
            "lastname": fields.last_name,
            "phone": fields.phone,
            "jobtitle": fields.job_title,
        }
        return {key: value for key, value in values.items() if value}

    async def find_by_email(self, email: str) -> RemoteContact | None:
        body = {
            "filterGroups": [
                {
                    "filters": [
                        {"propertyName": "email", "operator": "EQ", "value": email}
                    ]
                }
            ],
            "properties": HUBSPOT_PROPERTIES,
            "limit": 1,
        }
        response = await send(
            "POST",
            f"{HUBSPOT_BASE_URL}/crm/v3/objects/contacts/search",
            expected=(200,),
            headers=self._headers,
            json_body=body,
        )
        results = response.json().get("results", [])
        return self._record(results[0]) if results else None

    async def create(self, fields: ContactFields) -> str:
        response = await send(
            "POST",
            f"{HUBSPOT_BASE_URL}/crm/v3/objects/contacts",
            expected=(201,),
            headers=self._headers,
            json_body={"properties": self._properties(fields)},
        )
        remote_id = response.json().get("id")
        if not isinstance(remote_id, str) or not remote_id:
            raise _as_error("HubSpot did not return an ID for the new contact.")
        return remote_id

    async def update(self, remote_id: str, fields: ContactFields) -> None:
        await send(
            "PATCH",
            f"{HUBSPOT_BASE_URL}/crm/v3/objects/contacts/{quote(remote_id, safe='')}",
            expected=(200,),
            headers=self._headers,
            json_body={"properties": self._properties(fields)},
        )

    async def modified_since(
        self, since: datetime, cursor: str | None
    ) -> tuple[list[RemoteContact], str | None]:
        epoch_ms = int(since.replace(tzinfo=timezone.utc).timestamp() * 1000)
        body: dict = {
            "filterGroups": [
                {
                    "filters": [
                        {
                            "propertyName": "lastmodifieddate",
                            "operator": "GTE",
                            "value": str(epoch_ms),
                        }
                    ]
                }
            ],
            "sorts": [{"propertyName": "lastmodifieddate", "direction": "ASCENDING"}],
            "properties": HUBSPOT_PROPERTIES,
            "limit": HUBSPOT_PAGE_SIZE,
        }
        if cursor:
            body["after"] = cursor
        response = await send(
            "POST",
            f"{HUBSPOT_BASE_URL}/crm/v3/objects/contacts/search",
            expected=(200,),
            headers=self._headers,
            json_body=body,
        )
        payload = response.json()
        contacts = [self._record(record) for record in payload.get("results", [])]
        next_cursor = (payload.get("paging") or {}).get("next", {}).get("after")
        return contacts, next_cursor
