from __future__ import annotations

import json
import time
from dataclasses import dataclass
from email.message import Message
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class InfraiError(Exception):
    def __init__(self, code: str, details: dict[str, Any], status: int) -> None:
        super().__init__(f"{code}: {details.get('message', 'request rejected')}")
        self.code = code
        self.details = details
        self.status = status


class InfraiTransportError(Exception):
    pass


@dataclass(frozen=True)
class HttpResult:
    status: int
    headers: Message
    body: bytes


Transport = Callable[[Request], HttpResult]


def _urlopen_transport(request: Request) -> HttpResult:
    try:
        with urlopen(request, timeout=15) as response:
            return HttpResult(response.status, response.headers, response.read())
    except HTTPError as exc:
        return HttpResult(exc.code, exc.headers, exc.read())
    except URLError as exc:
        raise InfraiTransportError(str(exc.reason)) from exc


class InfraiDnsClient:
    def __init__(
        self,
        api_key: str,
        *,
        transport: Transport = _urlopen_transport,
        sleep: Callable[[float], None] = time.sleep,
        max_attempts: int = 4,
    ) -> None:
        self._api_key = api_key
        self._transport = transport
        self._sleep = sleep
        self._max_attempts = max_attempts
        self._base_url = "https://api.infrai.cc"

    def get_domain(self, domain: str) -> dict[str, Any]:
        return self._request("GET", "/v1/dns/domain/get", query={"domain": domain})

    def list_records(self, zone_id: str) -> list[dict[str, Any]]:
        data = self._request("GET", "/v1/dns/record/list", query={"zone_id": zone_id})
        records = data.get("records", data) if isinstance(data, dict) else data
        if not isinstance(records, list):
            raise InfraiTransportError("record list response has an unexpected shape")
        return records

    def upsert_record(
        self,
        *,
        zone_id: str,
        name: str,
        content: str,
        ttl: int,
        idempotency_key: str,
    ) -> dict[str, Any]:
        return self._request(
            "PUT",
            "/v1/dns/record/upsert",
            body={
                "zone_id": zone_id,
                "record_type": "A",
                "name": name,
                "content": content,
                "ttl": ttl,
            },
            idempotency_key=idempotency_key,
        )

    def _request(
        self,
        method: str,
        path: str,
        *,
        query: dict[str, str] | None = None,
        body: dict[str, Any] | None = None,
        idempotency_key: str | None = None,
    ) -> Any:
        url = f"{self._base_url}{path}"
        if query:
            url = f"{url}?{urlencode(query)}"
        headers = {"Authorization": f"Bearer {self._api_key}", "Accept": "application/json"}
        payload = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            payload = json.dumps(body).encode("utf-8")
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key

        for attempt in range(self._max_attempts):
            result = self._transport(Request(url, data=payload, headers=headers, method=method))
            try:
                envelope = json.loads(result.body)
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                raise InfraiTransportError(f"invalid JSON response (HTTP {result.status})") from exc

            if not envelope.get("ok"):
                error = envelope.get("error") or {}
                if result.status == 429 and attempt + 1 < self._max_attempts:
                    retry_after = result.headers.get("Retry-After")
                    delay = float(retry_after) if retry_after else float(2**attempt)
                    self._sleep(delay)
                    continue
                raise InfraiError(str(error.get("code", "REQUEST_REJECTED")), error, result.status)
            if result.status >= 500:
                raise InfraiTransportError(f"upstream HTTP {result.status}")
            return envelope.get("data")
        raise InfraiTransportError("retry budget exhausted")

