from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PlayerAssetState:
    pending_uploads: int
    replicated_assets: int
    total_assets: int


@dataclass(frozen=True)
class LiveEventState:
    active_events: int


@dataclass(frozen=True)
class ModerationQueueState:
    pending_items: int
    allowed_pending_items: int


@dataclass(frozen=True)
class CutoverReadiness:
    ready: bool
    blockers: tuple[str, ...]


def assess_cutover(
    assets: PlayerAssetState,
    events: LiveEventState,
    moderation: ModerationQueueState,
) -> CutoverReadiness:
    blockers: list[str] = []
    if assets.pending_uploads > 0 or assets.replicated_assets != assets.total_assets:
        blockers.append("player assets are still moving")
    if events.active_events > 0:
        blockers.append("a live event is active")
    if moderation.pending_items > moderation.allowed_pending_items:
        blockers.append("moderation queue is above its cutover limit")
    return CutoverReadiness(ready=not blockers, blockers=tuple(blockers))

