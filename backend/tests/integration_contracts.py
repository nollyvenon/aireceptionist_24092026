"""Recorded provider contracts for the integration tests.

A contract is a JSON file in tests/contracts/. It lists the HTTP interactions one provider scenario is expected
to make, in order, with the exact request (method, URL, query, body) and the recorded response. The
RecordedContract transport replays them. Any request that does not match the next recorded interaction is a
contract failure, and the test fails with the mismatch. A contract that is not fully used is also a failure.

Values in a contract can be a literal, or {"$regex": "..."} for a part that changes between runs (such as a
timestamp in a query). Every contract names its source. None of them was recorded from a live provider
sandbox, because no sandbox credentials were available; each one is authored from the provider's published
API documentation.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl

import httpx

from app.services.integrations import transport

CONTRACT_DIR = Path(__file__).resolve().parent / "contracts"
PUBLIC_ADDRESS = "93.184.216.34"


class ContractMismatchError(AssertionError):
    """A request did not match the recorded contract, or the contract was not fully used."""


def _match(expected: Any, actual: Any, path: str) -> None:
    if isinstance(expected, dict) and set(expected) == {"$regex"}:
        if (
            not isinstance(actual, str)
            or re.fullmatch(expected["$regex"], actual) is None
        ):
            raise ContractMismatchError(
                f"{path}: {actual!r} does not match /{expected['$regex']}/"
            )
        return
    if isinstance(expected, dict):
        if not isinstance(actual, dict) or set(expected) != set(actual):
            keys = sorted(actual) if isinstance(actual, dict) else actual
            raise ContractMismatchError(
                f"{path}: keys {keys!r} differ from recorded {sorted(expected)!r}"
            )
        for key in expected:
            _match(expected[key], actual[key], f"{path}.{key}")
        return
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(expected) != len(actual):
            raise ContractMismatchError(f"{path}: list differs from the recorded list")
        for index, (want, got) in enumerate(zip(expected, actual)):
            _match(want, got, f"{path}[{index}]")
        return
    if expected != actual:
        raise ContractMismatchError(
            f"{path}: {actual!r} differs from recorded {expected!r}"
        )


class RecordedContract:
    """Replays one contract in order. Each request must match the next recorded interaction."""

    def __init__(self, name: str) -> None:
        data = json.loads((CONTRACT_DIR / f"{name}.json").read_text(encoding="utf-8"))
        self.name = name
        self.source: str = data["source"]
        self._pending: list[dict] = list(data["interactions"])
        self.matched: list[str] = []
        self.mismatches: list[str] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        try:
            return self._respond(request)
        except ContractMismatchError as exc:
            self.mismatches.append(str(exc))
            raise

    def _respond(self, request: httpx.Request) -> httpx.Response:
        label = f"{request.method} {request.url.copy_with(query=None)}"
        if not self._pending:
            raise ContractMismatchError(f"{self.name}: unexpected request {label}")
        recorded = self._pending.pop(0)
        expected = recorded["request"]
        if request.method != expected["method"]:
            raise ContractMismatchError(
                f"{self.name}: method {request.method} != {expected['method']}"
            )
        want_url = expected["url"]
        got_url = str(request.url.copy_with(query=None))
        if got_url != want_url:
            raise ContractMismatchError(f"{self.name}: URL {got_url} != {want_url}")
        _match(
            expected.get("query", {}), dict(request.url.params), f"{self.name}.query"
        )
        if "json" in expected:
            _match(
                expected["json"],
                json.loads(request.content or b"null"),
                f"{self.name}.json",
            )
        if "form" in expected:
            _match(
                expected["form"],
                dict(
                    parse_qsl(request.content.decode("utf-8"), keep_blank_values=True)
                ),
                f"{self.name}.form",
            )
        for header, value in expected.get("headers", {}).items():
            _match(
                value, request.headers.get(header, ""), f"{self.name}.headers.{header}"
            )
        self.matched.append(label)
        return self._recorded_response(recorded["response"])

    @staticmethod
    def _recorded_response(response: dict) -> httpx.Response:
        if "json" in response:
            return httpx.Response(response["status"], json=response["json"])
        return httpx.Response(
            response["status"], content=response.get("text", "").encode("utf-8")
        )

    def assert_complete(self) -> None:
        if self.mismatches:
            raise ContractMismatchError(
                f"{self.name}: {len(self.mismatches)} mismatch(es): {self.mismatches}"
            )
        if self._pending:
            remaining = [item["request"]["url"] for item in self._pending]
            raise ContractMismatchError(
                f"{self.name}: recorded interactions were not replayed: {remaining}"
            )


def use_contract(name: str) -> RecordedContract:
    """Route every provider call through the named contract, resolving every host to a public address."""
    contract = RecordedContract(name)
    transport.override_transport(
        httpx.MockTransport(contract.handle), resolver=lambda host: [PUBLIC_ADDRESS]
    )
    return contract


def reset_transport() -> None:
    transport.override_transport(None, None)
