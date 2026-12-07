FROM golang:1.24-alpine AS build
WORKDIR /src
COPY apps/telemetry/go.mod apps/telemetry/go.sum ./
RUN go mod download
COPY apps/telemetry/ ./
RUN CGO_ENABLED=0 go build -trimpath -o /ingester ./cmd/ingester
RUN CGO_ENABLED=0 go build -trimpath -o /simulator ./cmd/simulator

FROM alpine:3.21
RUN adduser -D -u 10001 telemetry && mkdir /recordings && chown telemetry /recordings
COPY --from=build /ingester /usr/local/bin/ingester
COPY --from=build /simulator /usr/local/bin/simulator
COPY apps/api/app/config/ /etc/telemetry/
ENV TELEMETRY_CONFIG_DIR=/etc/telemetry
USER telemetry
ENTRYPOINT ["ingester"]
