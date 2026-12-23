---
description: "Use when a test or integration check needs a disposable database or service, such as a containerized PostgreSQL or local service, instead of a shared or production instance."
---
# Disposable Test Containers

Use these rules when a test needs a database or service that is not already available locally. Create a disposable container for that test instead of pointing it at a shared, staging, or production system.

## Before starting

- Confirm the container runtime (`podman` or `docker`), the required image, port, schema, and setup steps. Prefer Podman when it is available.
- Choose a unique container name and a free loopback port. Bind published ports to `127.0.0.1`, never to all interfaces.
- Pin an explicit image tag; do not use `latest`.
- Keep credentials out of command arguments, logs, and repository files. Generate temporary passwords or tokens and store them in owner-only files (`chmod 600`) or environment variables. Never print them.
- Never point the test at a shared database or service. Tests that allocate IDs, write data, or make external requests need their own disposable instance.

## Start and prepare

1. Start the container in the background with a unique name and a label that marks it as disposable, for example `--label org.example.test-container=true`. Pass secrets through a private env file or a temporary environment variable.
2. Wait for readiness with the image's health check or a readiness query. Do not rely on a fixed sleep.
3. Prepare the instance using the repository's migration, schema, or setup command and checked-in SQL or fixtures. Do not rebuild schema from notes or memory.
4. Verify the prepared state with a read-only query or health endpoint before running tests.
5. If the test also needs a local service, start it on a loopback address with a scratch configuration or owner-only config file, and record its PID so it can be stopped.

Example start command:

```bash
ENV_FILE=$(mktemp)
chmod 600 "$ENV_FILE"
printf 'POSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 16)" > "$ENV_FILE"
podman run -d --name test-db-$$ \
  -p 127.0.0.1:55432:5432 \
  --env-file "$ENV_FILE" \
  --label org.example.test-container=true \
  docker.io/library/postgres:17
```

## Run the tests

- Set the test's documented environment variables to the disposable host, port, database, user, password, and service URL.
- Run the repository's documented test command for the specific tests. Check that the runner reports the expected test count; a runner that exits 0 without collecting tests is not a pass.
- Confirm the tests pass with no skips. A skipped test that needs the disposable environment is not a pass; do not weaken its guards.
- Keep the test output or log as validation evidence without printing credentials.

## Clean up

- Always clean up, including after setup or test failures: stop any local service you started, remove the container with `podman rm -f <name>` (or `docker rm -f <name>`), and delete temporary credential and configuration files.
- Confirm the container and service are gone before reporting completion. Leave the container running only when the user asks to keep it as evidence, and say so.
- Never leave a test container, temporary service, or credential file behind between tasks.
