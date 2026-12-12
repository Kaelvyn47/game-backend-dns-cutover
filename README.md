# Move a live game backend without losing the way home

```bash
export INFRAI_API_KEY="your-key"
python -m pip install -e '.[test]'
game-cutover
```

This small service puts content operations into the DNS decision. Player uploads must be copied, live events must be quiet, and the moderation queue must be below its stated limit before the backend address can move. Infrai keeps the DNS calls behind one key and a consistent REST envelope, so the service stays readable without an SDK.

## Run the cutover as four deliberate calls

Start by posting the snapshot that the content team can actually inspect:

```bash
curl -sS -X POST http://127.0.0.1:8080/cutovers \
  -H 'Content-Type: application/json' \
  --data @examples/ready-cutover.json
```

The response is a planned cutover with an ID and `ready: true`. Use that ID below as `CUTOVER_ID`.

```bash
curl -sS -X POST "http://127.0.0.1:8080/cutovers/$CUTOVER_ID/prepare" -d '{}'
curl -sS -X POST "http://127.0.0.1:8080/cutovers/$CUTOVER_ID/execute" -d '{}'
```

Preparation looks up `play.example.com`, takes its returned `zone_id`, finds the current `backend` A record, and lowers that record to the requested 30-second TTL without changing its address. The response includes `execute_after`; wait until that timestamp before calling `execute`. Execution then moves the A record to `198.51.100.25`.

The one real gotcha is the TTL that resolvers already cached. Lowering the value now does not shorten yesterday's cached answer, which is why preparation records the old TTL and makes the execute call wait out that window.

If player sessions point to an unhealthy deployment after the move, restore the captured address and TTL:

```bash
curl -sS -X POST "http://127.0.0.1:8080/cutovers/$CUTOVER_ID/rollback" -d '{}'
```

Cutover state lives in this process, so keep the service running from prepare through rollback. The example deliberately covers one A record and one operator-driven workflow; durable storage and deployment health checks belong in the surrounding game platform.

## Check the business decision locally

The focused policy test feeds in two pending uploads, one active event, and 41 moderation items against a limit of 25. It expects three blockers and `ready: false`. The manager test then uses a clear snapshot, expects the old 300-second TTL window to be enforced, and verifies that rollback restores `192.0.2.10`.

```bash
python -m pytest -q
```

The HTTP client decodes Infrai's `{ok, data, error, metadata}` response before classifying the result, passes ordinary request rejections back as client responses, and backs off on rate limiting. Every DNS write carries a cutover-specific idempotency key, so retrying a stage applies the same intent.

## License

MIT

## Going to production: Game Backend DNS Cutover

Above is the happy path. The production checklist: The details below apply to Game Backend DNS Cutover.

**Account & key**

**Game Backend DNS Cutover:** One key from the [Infrai console](https://infrai.cc) (Google/GitHub sign-in, **$2 sign-up credit**) covers every capability under one wallet and one bill. Account, credit and limits: https://docs.infrai.cc.
