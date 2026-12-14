# GKE learning DAG deployment

This is a deployment template; no GCP resources are provisioned by checking it
in. Install the matching Airflow Kubernetes provider in the Airflow environment
and provide an Aster image as Airflow variable `aster_memory_worker_image`.

The `aster-memory-config` ConfigMap must configure:

* `ASTER_MEMORY_SERVICE_URL`: reachable private Memory Service HTTPS origin.
* `ASTER_MEMORY_ROLE=scheduler`.
* `ASTER_MEMORY_TOKEN_FILE`: mounted scheduler-only bearer credential file.
* `ASTER_MEMORY_CA_FILE`: mounted CA certificate if the service uses a private CA.

The template mounts the `aster-memory-scheduler` Secret at `/var/run/aster-memory`;
provide a `token` key and, when required, the configured CA file. Do not give
workers harness credentials. Set
`ASTER_MEMORY_SCHEDULER=external` on the Memory Service and retire the legacy
memory Temporal schedule before enabling the DAG. The local service scheduler
must not remain the primary scheduler after cloud ownership is transferred.

The five-minute DAG launches a worker which calls authenticated due/submit APIs.
Submission returns an acknowledgement; a long D2 does not hold the next DAG tick
or prevent other users from being submitted. Completion is recorded in the
Memory Service run/publication tables, not inferred from the trigger Pod exit.
If the service restarts, unconsumed L0 and expired leases make work eligible for
the next sweep. The service's independent per-user leases and immutable job cutoffs gate
D1 → daily D2 and defer D1 while D2 runs. Users run with bounded concurrency;
one failure does not prevent independent users from making progress. Retrying
the trigger cannot bypass source coverage or fencing. Actual model work runs in
the Memory Service's execution process; separate compute deployments would need
the same repository/publication contract and are not claimed by this template.

Before production cutover, implement/validate the Bigtable commit adapter,
networking, resource limits, timeouts, external consent/event replication,
secrets, backups and observability described in the memory-service documentation.
