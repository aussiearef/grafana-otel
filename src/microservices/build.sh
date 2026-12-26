#!/bin/bash

docker buildx inspect multiarch-builder >/dev/null 2>&1 || \
docker buildx create --name multiarch-builder --use --bootstrap

docker buildx use multiarch-builder

docker buildx build \
  --platform linux/amd64,linux/arm64 \
  -f Dockerfile.storefront \
  -t aussiearef/grafana-otel:storefront \
  --push .

docker buildx build \
  --platform linux/amd64,linux/arm64 \
  -f Dockerfile.order \
  -t aussiearef/grafana-otel:order \
  --push .

docker buildx build \
  --platform linux/amd64,linux/arm64 \
  -f Dockerfile.payment \
  -t aussiearef/grafana-otel:payment \
  --push .

  docker buildx build \
  --platform linux/amd64,linux/arm64 \
  -f Dockerfile \
  -t aussiearef/grafana-otel:ai-observability \
  --push .