
<!--
  Title: Mastering Observability with Grafana, OpenTelemetry, and Prometheus
  Description: A comprehensive, hands-on course on modern enterprise observability, distributed systems, and AI observability.
  Author: Aref Karimi
-->

# Mastering Observability with Grafana, OpenTelemetry, and Prometheus

Build a modern, enterprise-grade observability platform using Grafana, OpenTelemetry, Prometheus, Alloy, Loki, Tempo and Mimir.

[![Grafana Course](https://img-c.udemycdn.com/course/750x422/1473698_386a_16.jpg)](https://www.udemy.com/course/grafana-graphite-and-statsd-visualize-metrics/?referralCode=F9360D03CB430529BEAD)

This repository contains the source code, configurations and practical learning resources for the Udemy course [Mastering Observability with Grafana, OpenTelemetry, and Prometheus](https://www.udemy.com/course/grafana-graphite-and-statsd-visualize-metrics/?referralCode=F9360D03CB430529BEAD) by Aref Karimi.

This third generation of the course has been completely redesigned around modern enterprise architecture principles, with OpenTelemetry at the foundation of an integrated observability platform.

## What You Will Learn

- Modern observability architecture and telemetry signals
- Application instrumentation with OpenTelemetry
- Telemetry collection and processing with Grafana Alloy
- Metrics collection and querying with Prometheus and PromQL
- Dashboard design and telemetry exploration with Grafana
- Centralised alerting, notification routing and alerting as code
- Log aggregation and querying with Grafana Loki and LogQL
- Distributed tracing with Grafana Tempo and TraceQL
- Service graphs and correlation of metrics, logs and traces
- Scalable, multi-tenant metrics storage with Grafana Mimir
- Cloud object storage using AWS S3
- Distributed deployment using Kubernetes and Helm
- Grafana administration, access management and single sign-on
- AI observability and AI-powered observability

## Observability Architecture

The learning environment integrates the following open-source technologies:

| Technology | Purpose |
|---|---|
| OpenTelemetry | Application instrumentation and telemetry generation |
| Grafana Alloy | Telemetry collection, processing and forwarding |
| Prometheus | Metrics collection, storage and querying |
| Grafana Loki | Log aggregation and querying |
| Grafana Tempo | Distributed trace storage and querying |
| Grafana Mimir | Scalable, multi-tenant metrics storage |
| Grafana | Visualisation, telemetry exploration and centralised alerting |

## Distributed E-Commerce Application

Rather than relying on disconnected examples, the course uses a distributed e-commerce application that continuously generates realistic observability signals.

The application consists of three interconnected microservices:

- **Storefront:** Handles customer checkout requests.
- **Order Service:** Processes customer orders.
- **Payment Service:** Processes payment transactions and simulates payment failures.

The microservices are implemented in Python using FastAPI and instrumented with OpenTelemetry to generate metrics, logs and distributed traces.

A traffic simulator continuously generates application requests, including successful transactions and simulated failures, providing a realistic environment for monitoring, troubleshooting and incident investigation.

The microservice source code is available in the `src/microservices` directory.

No programming experience is required to launch the learning environment.

## Getting Started

The entire core observability environment can be deployed locally using Docker Compose. There is no need to install or configure each observability component individually.

### Prerequisites

- Git
- Docker Engine or Docker Desktop
- Docker Compose V2

### Clone the Repository

```bash
git clone https://github.com/aussiearef/grafana-otel.git
cd grafana-otel/docker
```

### Launch the Observability Stack

```bash
docker compose up -d
```

Check the status of the containers:

```bash
docker compose ps
```

Allow the services sufficient time to initialise and generate telemetry.

### Access Grafana

Open the following URL in your browser:

http://localhost:3000

Default credentials for the local learning environment:

- Username: `admin`
- Password: `admin`

Grafana data sources are automatically provisioned as part of the deployment.

Once the environment is running, you can explore application metrics, logs and traces using Grafana Explore, Drilldown and dashboards.

### Stop the Environment

```bash
docker compose down
```

## AI and Observability

The course explores artificial intelligence from two complementary perspectives.

### AI Observability

Learn how to monitor AI applications and workloads, including token consumption, inference costs, response times and operational performance.

### AI-Powered Observability

Explore how artificial intelligence can assist observability engineers with anomaly detection, incident investigation and root cause analysis.

## Learning Environment

The Docker Compose environment is designed specifically for hands-on learning. Advanced topics extend the core environment to cover cloud object storage, distributed deployments, Kubernetes and enterprise administration.

The local configuration is intended for educational purposes and should not be used unchanged in production environments. Production deployments require appropriate security controls, authentication, resource allocation, persistent storage and high-availability configurations.

## About the Instructor

Aref Karimi is an Enterprise Architecture Lead with over 15 years of technology experience. He holds a Master's degree in Computer Engineering and an Executive Master's degree in Technology Management from the University of Technology Sydney (UTS).

This course represents the third generation of his bestselling Grafana course on Udemy, originally launched in 2018.

## Enrol in the Course

Learn how to architect, deploy and operate an integrated observability platform for traditional applications, distributed systems and modern AI workloads.

[Mastering Observability with Grafana, OpenTelemetry, and Prometheus on Udemy](https://www.udemy.com/course/grafana-graphite-and-statsd-visualize-metrics/?referralCode=F9360D03CB430529BEAD)
