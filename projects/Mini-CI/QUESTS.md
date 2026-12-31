# Mini CI quests

Choose the next quest from what the owner wants to build and needs to learn. These are
directions, not folders to generate now. Keep one quest active in `TUTOR.md`.

Default order: one command, the queue, the database, the API, isolation, the container, the
cluster, then reliability.

## Local core

**One command, one run.** A CLI takes a command, runs it in a subprocess with a timeout, captures
stdout, stderr, exit code and duration, and writes a JSON result. Rust basics: types, ownership,
Result and error types, process spawning. Finish when a passing and a failing command both
produce correct JSON and a timeout kills the child.

**The job queue.** Define a Job and its states (queued, running, done, failed) and reject invalid
transitions. A worker loop pulls jobs in order with a concurrency limit. Reuse the ring buffer or
min-heap ideas from Go Algorithms where they fit. Finish when queued jobs run in order, limits are
respected, and a cancel state is tested.

**The database.** SQLite through rusqlite with its bundled C source. Tables for jobs, runs and
log chunks; queries for submit, claim, finish and list; a migration step. Finish when a restart
keeps history and a job left running by a crash is requeued on boot.

**The HTTP API.** Submit a job, read status, stream the log, cancel a job. JSON in and out,
strict validation, one error shape. Finish when a request can submit and follow a job to
completion and a malformed request is refused with a useful error.

## Real runs

**Isolation.** Run each job in a workspace checkout under the runner's limits: working directory,
environment allowlist, wall-clock timeout, output cap, process group kill. Finish when a runaway
job cannot outlive its timeout and cannot see the runner's files.

**The container.** Write a Containerfile that builds the runner statically or minimal, runs as a
non-root user, and has a health check. Run jobs through a container runtime, then run the runner
itself in a container with a mounted workspace and database volume. Finish when one container
image serves the same API as the local build.

**The cluster.** Write the manifests: Deployment or StatefulSet, Service, persistent volume for
the database, readiness and liveness probes, resource limits. Bring up k3s in Lima or kind, ship
with the coach's script, and prove submit, stream and cancel through the cluster. Finish when a
job survives a pod restart.

## Hardening

**Reliability and polish.** Retries with backoff, idempotent submission keys, graceful shutdown
that finishes or requeues running jobs, structured logs and counters, and a minimal web page or
CLI client. Finish when a killed pod loses no submitted job.

## Readiness

At the May 2027 checkpoint, the owner traces the job state machine and schema by hand, explains
one concurrency decision and one Kubernetes decision, and diagnoses a seeded failure from the
first check that catches it. The coach writes the summary from demonstrated work.
