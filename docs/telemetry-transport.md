# Core NATS telemetry transport

The Go simulator publishes to Core NATS and the Go collector subscribes, normalizes,
and batches inserts into ClickHouse. Compose uses `nats://nats:4222`. Neither
the broker port nor its health endpoint on 8222 is published to the host.

A subject such as `dc.telemetry.rack.rack-a01` maps to the stored
`source_topic` of `dc/telemetry/rack/rack-a01`. New rows use
`source=nats-ingest`. Normalize or include both labels in any external query
that filters on `source`. Existing rows retain their original labels.

Core NATS delivers at most once. Both clients reconnect, and the collector
resubscribes automatically. Messages sent during a disconnect or lost before
ClickHouse persistence are not replayed. JetStream adds persistence and replay
and would need a separate delivery contract. [NATS delivery semantics](https://docs.nats.io/nats-concepts/jetstream)

## Validate against ClickHouse

Run from the repository root with Docker running:

```sh
python3 scripts/nats/compose_smoke.py
```

The check starts an isolated Compose project and runs eight deterministic
simulation frames per transport. It compares all 208 rows after aligning source
times to the fixture start, excluding receive time and checking each transport
label separately. It restarts NATS during live traffic, checks reconnect logs and
container IDs, and confirms that new rows arrive. It then switches both Go
services to MQTT and compares another 208 rows with the original MQTT fixture.

## Switch an existing local stack

Update the checkout and use the same Compose project and environment. Stop the
simulator first so it cannot publish across the switch:

```sh
docker compose --env-file deploy/compose/.env -f deploy/compose/docker-compose.yml stop simulator
docker compose --env-file deploy/compose/.env -f deploy/compose/docker-compose.yml up -d --build ingest
docker compose --env-file deploy/compose/.env -f deploy/compose/docker-compose.yml logs --tail 30 ingest
docker compose --env-file deploy/compose/.env -f deploy/compose/docker-compose.yml up -d simulator
```

After verifying new telemetry, stop an older Mosquitto container if it is still
running and no clients need it. The old broker is accessible to the Compose
command with `--profile mqtt-rollback`.

## Roll back to MQTT

Stop the simulator before switching and wait for ingest to start before
resuming publication. The databases and recordings stay in the same volumes.

```sh
docker compose --env-file deploy/compose/.env -f deploy/compose/docker-compose.yml stop simulator
docker compose --env-file deploy/compose/.env -f deploy/compose/docker-compose.yml \
  -f deploy/compose/mqtt.rollback.yml up -d ingest
docker compose --env-file deploy/compose/.env -f deploy/compose/docker-compose.yml \
  -f deploy/compose/mqtt.rollback.yml logs --tail 30 ingest
docker compose --env-file deploy/compose/.env -f deploy/compose/docker-compose.yml \
  -f deploy/compose/mqtt.rollback.yml up -d simulator
```

To also use a Python worker, append its rollback file after
`mqtt.rollback.yml`. Recreate Prometheus alongside a Python collector so its
scrape configuration switches with the collector. To return to NATS, use the
base-file commands above.
