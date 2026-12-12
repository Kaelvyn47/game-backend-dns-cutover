from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from .cutover_policy import (
    CutoverReadiness,
    LiveEventState,
    ModerationQueueState,
    PlayerAssetState,
    assess_cutover,
)
from .infrai_dns import InfraiDnsClient


@dataclass(frozen=True)
class CutoverRequest:
    domain: str
    record_name: str
    new_address: str
    short_ttl: int
    assets: PlayerAssetState
    events: LiveEventState
    moderation: ModerationQueueState

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "CutoverRequest":
        return cls(
            domain=str(value["domain"]),
            record_name=str(value["record_name"]),
            new_address=str(value["new_address"]),
            short_ttl=int(value["short_ttl"]),
            assets=PlayerAssetState(**value["assets"]),
            events=LiveEventState(**value["events"]),
            moderation=ModerationQueueState(**value["moderation"]),
        )


@dataclass
class Cutover:
    cutover_id: str
    request: CutoverRequest
    readiness: CutoverReadiness
    phase: str
    zone_id: str | None = None
    previous_record: dict[str, Any] | None = None
    execute_after: str | None = None

    def public(self) -> dict[str, Any]:
        return {
            "cutover_id": self.cutover_id,
            "phase": self.phase,
            "ready": self.readiness.ready,
            "blockers": list(self.readiness.blockers),
            "execute_after": self.execute_after,
            "request": asdict(self.request),
        }


class CutoverManager:
    def __init__(self, dns: InfraiDnsClient) -> None:
        self._dns = dns
        self._cutovers: dict[str, Cutover] = {}

    def plan(self, request: CutoverRequest) -> Cutover:
        readiness = assess_cutover(request.assets, request.events, request.moderation)
        cutover = Cutover(uuid4().hex, request, readiness, "planned" if readiness.ready else "blocked")
        self._cutovers[cutover.cutover_id] = cutover
        return cutover

    def prepare(self, cutover_id: str, now: datetime | None = None) -> Cutover:
        cutover = self._require(cutover_id)
        if not cutover.readiness.ready or cutover.phase != "planned":
            raise ValueError("cutover is not ready for TTL preparation")
        domain = self._dns.get_domain(cutover.request.domain)
        zone_id = str(domain["zone_id"])
        current = self._find_record(zone_id, cutover.request.record_name)
        old_ttl = int(current["ttl"])
        self._dns.upsert_record(
            zone_id=zone_id,
            name=cutover.request.record_name,
            content=str(current["content"]),
            ttl=cutover.request.short_ttl,
            idempotency_key=f"{cutover.cutover_id}:prepare",
        )
        clock = now or datetime.now(timezone.utc)
        cutover.zone_id = zone_id
        cutover.previous_record = current
        cutover.execute_after = (clock + timedelta(seconds=old_ttl)).isoformat()
        cutover.phase = "prepared"
        return cutover

    def execute(self, cutover_id: str, now: datetime | None = None) -> Cutover:
        cutover = self._require(cutover_id)
        clock = now or datetime.now(timezone.utc)
        if cutover.phase != "prepared" or not cutover.execute_after:
            raise ValueError("cutover has not been prepared")
        if clock < datetime.fromisoformat(cutover.execute_after):
            raise ValueError("the previous TTL window is still open")
        self._dns.upsert_record(
            zone_id=str(cutover.zone_id),
            name=cutover.request.record_name,
            content=cutover.request.new_address,
            ttl=cutover.request.short_ttl,
            idempotency_key=f"{cutover.cutover_id}:execute",
        )
        cutover.phase = "active"
        return cutover

    def rollback(self, cutover_id: str) -> Cutover:
        cutover = self._require(cutover_id)
        if cutover.phase != "active" or not cutover.previous_record:
            raise ValueError("cutover is not active")
        previous = cutover.previous_record
        self._dns.upsert_record(
            zone_id=str(cutover.zone_id),
            name=cutover.request.record_name,
            content=str(previous["content"]),
            ttl=int(previous["ttl"]),
            idempotency_key=f"{cutover.cutover_id}:rollback",
        )
        cutover.phase = "rolled_back"
        return cutover

    def _find_record(self, zone_id: str, name: str) -> dict[str, Any]:
        for record in self._dns.list_records(zone_id):
            if record.get("name") == name and record.get("record_type") == "A":
                return record
        raise ValueError(f"A record {name!r} was not found")

    def _require(self, cutover_id: str) -> Cutover:
        try:
            return self._cutovers[cutover_id]
        except KeyError as exc:
            raise ValueError("unknown cutover") from exc

