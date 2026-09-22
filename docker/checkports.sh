#!/usr/bin/env bash

# Define ports and their associated services
declare -A PORTS=(
  [3000]="Grafana"
  [3100]="Loki"
  [3200]="Tempo UI/API"
  [4317]="Alloy OTLP gRPC"
  [4318]="Alloy OTLP HTTP"
  [8000]="Storefront Microservice"
  [8001]="Order Microservice"
  [8002]="Payment Microservice"
  [9009]="Mimir"
  [9090]="Prometheus"
  [12345]="Alloy UI"
)

CONFLICTS=0

echo "Checking required OpenTelemetry and Grafana stack ports..."
echo "--------------------------------------------------------"

for PORT in $(echo "${!PORTS[@]}" | tr ' ' '\n' | sort -n); do
  # Check if port is in use using nc (netcat), lsof, or ss
  if lsof -Pi :$PORT -sTCP:LISTEN -t >/dev/null 2>&1 || nc -z 127.0.0.1 $PORT >/dev/null 2>&1; then
    echo "x Port $PORT (${PORTS[$PORT]}) is IN USE!"
    CONFLICTS=$((CONFLICTS + 1))
  else
    echo "o Port $PORT (${PORTS[$PORT]}) is AVAILABLE."
  fi
done

echo "--------------------------------------------------------"
if [ $CONFLICTS -eq 0 ]; then
  echo "All ports are clear! Ready to run docker compose up -d"
else
  echo "Found $CONFLICTS port conflict(s). Stop conflicting processes or containers before starting."
fi