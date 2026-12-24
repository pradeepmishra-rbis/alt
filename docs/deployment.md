# Deployment and operations

## Local

```bash
docker compose up --build --wait
```

This builds two images, creates the schema, loads synthetic data by running it through the real workflow, and starts everything. Ports open on this computer only: the web app on 3000 and the API on 8000.

Containers run without root and without Linux capabilities, and backend containers have a read-only file system.

## AWS

[deploy/terraform](../deploy/terraform) defines a demonstration environment. **It has been validated but never applied**, so expect to fix details on the first run.

```mermaid
flowchart TB
    people([Named networks only]) -->|TLS 1.3 or 1.2| alb[Load balancer]
    subgraph vpc [VPC, two zones]
        subgraph pub [Public subnets]
            alb
            nat[NAT gateway]
        end
        subgraph app [Application subnets, ECS Fargate]
            web[Web x2] --> api[API x2]
            api --> mcp[MCP]
            worker[Worker]
            sims[Identity and sponsor simulators]
        end
        subgraph data [Data subnets, no route out]
            rds[(RDS PostgreSQL)]
            msk[[MSK Kafka]]
            redis[(ElastiCache)]
        end
        alb --> web
        api --> rds
        api --> redis
        mcp --> rds
        worker --> rds
        worker <--> msk
    end
    sm[Secrets Manager] -.each process gets only its own.-> app
    app -.-> cw[CloudWatch logs and alarms]
```

| Choice | Reason |
|---|---|
| ECS Fargate | Containers without a cluster to run. The images also run on Kubernetes or another cloud |
| RDS, MSK and ElastiCache | Managed forms of standard products. Business code uses only PostgreSQL, Kafka and Redis protocols |
| Passwords created during apply | They go straight to Secrets Manager and never into Terraform's state file |
| Images named by digest | A deployment cannot change without a change in code |
| Access list required | The definitions refuse `0.0.0.0/0`, because the demonstration has no real sign-in |

```bash
cd deploy/terraform
terraform init -backend-config=backend.hcl   # bucket, key and region
terraform apply -var-file=demo.tfvars        # images, certificate, allowed_cidrs
$(terraform output -raw setup_command)       # schema and synthetic data
```

This creates billable resources. A deployment also needs traffic encryption between services, which the definitions do not include.

## Release and rollback

1. CI builds, tests, scans and runs the scenarios in containers.
2. The setup task applies migrations. They must work with both the old and the new code, so remove a column one release after its last use.
3. ECS replaces tasks and returns to the previous version if health checks fail.
4. Roll back code by naming the previous digest. Do not roll back ledger data. Post corrections.

## Observability

```bash
AITP_OTEL_ENDPOINT=http://jaeger:4318/v1/traces docker compose --profile observability up -d
```

| Signal | Where |
|---|---|
| Logs | JSON on standard output, each with the correlation and trace ID |
| Traces | <http://localhost:16686>. One trace follows a message from API to worker |
| Metrics | <http://localhost:9090>, from the API and the worker |
| Backlogs and dead letters | The Operations screen |
| Health | `/health` for the process, `/ready` with the database |

## Service levels

These are assumptions for the demonstration, not commitments.

| Objective | Target | Alert |
|---|---|---|
| API success | 99.9% over a month | Under 99.9% for 30 minutes |
| Submission response | 95% within 500 ms | Slower for 10 minutes |
| Event handling | 95% within 5 s | Slower for 5 minutes |
| Reconciliation | Complete by 7:00 next business day | No finished run for 15 minutes |
| Failed messages | Reviewed within 1 hour | Any open for 1 minute |

## Recovery

| Failure | Effect | Action |
|---|---|---|
| Kafka stops | Orders are accepted and wait in the outbox | None. The relay continues when it returns |
| Kafka loses its data | Published messages that were not handled are lost | Re-publish recent outbox rows. Inboxes ignore repeats |
| Worker stops | Processing pauses | Restart. Offsets move only after the database commit |
| Redis stops | Limits are counted per process | None |
| Sponsor is silent | Exception after three business days | Ask the sponsor, then retry with the same instruction ID |
| Database is lost | The platform stops | Restore to a point in time, then replay outbox rows and reconcile |

A proposed target for production is at most five minutes of lost data and one hour to recover. Neither has been tested.
