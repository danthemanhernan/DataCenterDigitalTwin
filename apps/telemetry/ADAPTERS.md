# Interchangeable ingestion adapters

The executable is a composition root. Protocol SDKs and HTTP storage code live
under `internal/adapters`, outside `internal/ingest`:

```text
Core NATS / MQTT / replay / future Kafka
                  |
             Source.Run
                  |
   Message {route, payload, receive time, source, ack, reject}
                  |
               Decoder
                  |
       bounded queue of Record
                  |
     Worker: batch, timer, retry, drain
                  |
             Sink.Insert
                  |
      acknowledge persisted records
```

`Source`, `Decoder`, and `Sink` are the three ports. The core imports no broker
SDK or database client. The legacy JSON decoder uses topic-like routes to derive
asset identity, but those routes are independent of a protocol's topic naming.
A future adapter can map Kafka headers, a NATS subject, or another address into
that route. A different decoder can handle another JSON schema, Protobuf or a
binary device payload without changing transport, buffering or storage logic.

## Available adapters

- `adapters/natsbus`: Core NATS publisher and source with bounded subscription buffers, reconnect, and best-effort delivery.
- `adapters/mqtt`: existing QoS 0 stream, automatic reconnect and subscription,
  callback backpressure, explicit log-and-drop policy for invalid packets.
- `adapters/replay`: finite NDJSON file, fail on invalid data, drain on EOF.
- `adapters/clickhouse`: HTTP JSONEachRow batches; optional async writes, always
  waiting for persistence acknowledgement when async is enabled.

Compose defaults to `INGEST_PROTOCOL=nats`. Standalone Go also accepts `mqtt` (its legacy default) and `replay`. Replay also requires
`INGEST_REPLAY_PATH=/path/to/input.ndjson`. Each line looks like:

```json
{"route":"dc/telemetry/rack/rack-a01","payload":{"metric":"rack_temp_c","value":24,"unit":"C","ts":"2026-12-05T12:00:00Z"}}
```

Replay rows use `source=replay-ingest`; MQTT retains `mqtt-ingest`. The physical
storage column `source_topic` contains the logical route for compatibility.
No Kafka or NATS client is implemented yet; adding those requires real broker
configuration and integration tests, not just selecting a protocol name.

## Implementing a durable source

Implement `Source.Run(ctx, emit)` and wire it in `cmd/ingester`. Stop fetching
and wait for all active emit calls before Run returns. A successful emit only
means queued: it is not an acknowledgement of persistence. Payload bytes must
remain immutable after emit returns (copy SDK-owned/reused buffers).

Provide each message's idempotent `Ack(ctx)` callback. The worker invokes it only
after `Sink.Insert` succeeds, in queue order. Failed inserts retain the batch;
failed acknowledgements retry without reinserting a successfully stored batch.
For multi-partition consumers, the adapter must preserve per-partition delivery
order and only commit contiguous persisted offsets. Kafka auto-commit must be
disabled. NATS JetStream consumers must use explicit acknowledgements and manage
ack-wait extension during backpressure/outages. Those rules belong to adapters,
not the generic worker.

Run must leave commit/ack connections usable during the drain. Implement
`io.Closer` to release those connections after the pipeline finishes settlement.
On shutdown, the worker uses a separate bounded context for inserts and acks;
unacknowledged deliveries remain eligible for broker redelivery. Implement a
`Reject` callback for durable dead-letter/rejection handling. Without one, an
invalid payload fails the source and remains unacknowledged. Logging and dropping
invalid data is an explicit choice of the current lossy MQTT adapter.

A sink must synchronously report success only after its persistence boundary is
satisfied. It must not retain or mutate the rows slice after Insert returns.
Timeouts after a server commit, broker redelivery and process crashes between
insert and ack can duplicate data. Stable sample IDs and an idempotent storage
strategy are still required before claiming accepted-message durability across
all failure windows. Existing MQTT QoS 0 remains lossy.

The tests exercise alternate sources and decoders, replay EOF, failed database
inserts, acknowledgement retries, cancellation during settlement, explicit
reject policy and closing connections only after acknowledgement.

The simulator follows the same separation: `internal/simulation` is pure model/time/RNG logic; `internal/adapters/simruntime` and `internal/adapters/natsbus` own transport publication, HTTP/control-file inputs, recordings, producer locks and PostgreSQL operational events. See [SIMULATOR.md](SIMULATOR.md).
