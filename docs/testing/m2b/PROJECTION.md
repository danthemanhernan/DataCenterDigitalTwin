# Alarm journal projection foundation

The pure Go `internal/alarmjournal` package rebuilds occurrence state from
an already-committed, ordered sequence. It is not hooked up to the simulator,
the alarm worker, PostgreSQL, or the console. Source definition (including
site/run), occurrence ID and transition ID are distinct. Ack and clear are
independent, and clearing frees the source to retrigger on a new occurrence
even if the old occurrence remains unacknowledged. Exact transition redelivery
is a no-op in this read model; an identity collision with different contents
fails instead of silently rewriting history.

From `apps/telemetry`: `go test -race ./internal/alarmjournal`. The tests
cover all four states, ack then clear, retrigger then ack of the earlier
occurrence, separate runs, and invalid journal histories.

This is synthetic evidence for the state projection only. It neither implements
or tests durable deduplication nor proves release behavior against Ignition.
Database commit-order persistence, restart tests, lifecycle timing/policy,
shelving, input staleness and console visibility remain separate work.
