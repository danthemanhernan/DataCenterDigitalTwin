FROM golang:1.25-alpine AS build
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY main.go ./
RUN CGO_ENABLED=0 go build -trimpath -o /mcp-server .

FROM alpine:3.21
RUN adduser -D -u 10001 mcp
COPY --from=build /mcp-server /usr/local/bin/mcp-server
USER mcp
ENTRYPOINT ["mcp-server"]
