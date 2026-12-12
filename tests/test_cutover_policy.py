from game_cutover.cutover_policy import (
    LiveEventState,
    ModerationQueueState,
    PlayerAssetState,
    assess_cutover,
)


def test_cutover_waits_for_content_work_to_settle() -> None:
    result = assess_cutover(
        PlayerAssetState(pending_uploads=2, replicated_assets=498, total_assets=500),
        LiveEventState(active_events=1),
        ModerationQueueState(pending_items=41, allowed_pending_items=25),
    )

    assert result.ready is False
    assert result.blockers == (
        "player assets are still moving",
        "a live event is active",
        "moderation queue is above its cutover limit",
    )


def test_cutover_opens_when_all_three_signals_are_clear() -> None:
    result = assess_cutover(
        PlayerAssetState(pending_uploads=0, replicated_assets=500, total_assets=500),
        LiveEventState(active_events=0),
        ModerationQueueState(pending_items=12, allowed_pending_items=25),
    )

    assert result.ready is True
    assert result.blockers == ()

