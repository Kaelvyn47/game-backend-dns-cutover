from datetime import datetime, timedelta, timezone

import pytest

from game_cutover.cutover_manager import CutoverManager, CutoverRequest
from game_cutover.cutover_policy import LiveEventState, ModerationQueueState, PlayerAssetState


class RecordingDns:
    def __init__(self) -> None:
        self.writes: list[dict[str, object]] = []

    def get_domain(self, domain: str) -> dict[str, str]:
        assert domain == "play.example.com"
        return {"zone_id": "zone-42"}

    def list_records(self, zone_id: str) -> list[dict[str, object]]:
        assert zone_id == "zone-42"
        return [{"record_type": "A", "name": "backend", "content": "192.0.2.10", "ttl": 300}]

    def upsert_record(self, **values: object) -> dict[str, object]:
        self.writes.append(values)
        return values


def test_prepare_wait_execute_and_rollback_preserve_the_incumbent() -> None:
    dns = RecordingDns()
    manager = CutoverManager(dns)  # type: ignore[arg-type]
    request = CutoverRequest(
        domain="play.example.com",
        record_name="backend",
        new_address="198.51.100.25",
        short_ttl=30,
        assets=PlayerAssetState(0, 500, 500),
        events=LiveEventState(0),
        moderation=ModerationQueueState(8, 25),
    )
    start = datetime(2026, 9, 23, 9, 0, tzinfo=timezone.utc)

    cutover = manager.plan(request)
    manager.prepare(cutover.cutover_id, start)
    with pytest.raises(ValueError, match="TTL window"):
        manager.execute(cutover.cutover_id, start + timedelta(seconds=299))
    manager.execute(cutover.cutover_id, start + timedelta(seconds=300))
    manager.rollback(cutover.cutover_id)

    assert [write["content"] for write in dns.writes] == [
        "192.0.2.10",
        "198.51.100.25",
        "192.0.2.10",
    ]
    assert dns.writes[0]["zone_id"] == "zone-42"
    assert cutover.phase == "rolled_back"

