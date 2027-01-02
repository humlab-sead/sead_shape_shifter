# Shape Shifter Operations Guide

Runbook for operators and maintainers of deployed Shape Shifter environments. The supported deployment uses rootless Podman; setup, lifecycle commands, multi-environment deployment, NGINX, and systemd procedures are documented in [deployment/container/README.md](../deployment/container/README.md) and [deployment/container/DEPLOYMENT.md](../deployment/container/DEPLOYMENT.md).

## Operational Invariants

- Run one backend worker. Project caches, locks, and in-memory singletons are process-local. Multiple workers can serve stale data and overwrite mapping sidecar changes made by another worker.
- Run the container as the deployment user with rootless Podman. `userns_mode: "keep-id"` maps the host UID/GID into the container for bind-mounted data.
- Project state is file-backed YAML. Do not edit one project concurrently from multiple operator sessions.
- The application serves plain HTTP. Terminate TLS at the NGINX reverse proxy or another trusted upstream.
- NGINX is the authentication boundary. It must authenticate the user, overwrite `X-Authenticated-User` with the verified identity, and proxy to the application port.
- Group grants need group IDs from the proxy. On a site that authenticates with `auth_basic`, NGINX derives `X-Authenticated-Groups` from the user name and a membership file, so a membership change needs a reload and is not recorded in the authorization audit log. See [NGINX group header](#nginx-group-header).
- `/api/v1/health` is the only unauthenticated API path. Keep the application port private to the proxy host.
- Java is required when projects use MS Access sources. Install UCanAccess with `make install-ucanaccess` from `deployment/container/` when the deployment image does not already contain the required JARs.

## Deployment Entry Points

Run the deployment as a dedicated Linux user from `~/container`, which holds a manual copy of the `deployment/container/` tree. Until images are published to GHCR (see [GHCR_IMAGE_RELEASE.md](./proposals/GHCR_IMAGE_RELEASE.md)), the tree is placed by copying it or refreshing it with `deployment/container-host/deploy/sync-to-deploy`; the `shape-shifter-container-release` manager is retired. See [Place the deployment files](../deployment/container/DEPLOYMENT.md#place-the-deployment-files). Configuration defaults to `~/config` and persistent data to `~/container-data`; `CONFIG_DIR` and `DATA_DIR` select both, and `~/container` holds neither. The supported first-start sequence is:

```bash
make setup
make build
make up
make healthcheck
```

Every lifecycle command runs from `~/container`: `make up`, `make down`, `make restart`, `make logs`, and `make status` all invoke `scripts/container.sh` there, and the systemd user unit calls the same dispatcher. Update the deployment files by syncing the reviewed tree with `sync-to-deploy` rather than editing files under `~/container` by hand.

Use [deployment/container/DEPLOYMENT.md](../deployment/container/DEPLOYMENT.md) for dedicated users, lingering, multiple environments, deployment helpers, NGINX installation, systemd services, and release or branch selection. Use [deployment/container/README.md](../deployment/container/README.md) for the complete Makefile command reference.

Each environment records its repository, ref, image, port, and path overrides in `~/config/deployment.env`. A build from `GIT_REF=dev` produces a `shape-shifter:dev` image; keep `IMAGE_NAME` aligned with that ref before `make up`. Image labels record the source commit, ref, repository, and build date.

## Runtime Configuration

Backend settings use the `SHAPE_SHIFTER_` prefix and are loaded from
`~/config/backend.env`, which `podman-compose.yml` passes as the service
`env_file`. The authoritative defaults are defined in
`backend/app/core/config.py`.

| Variable | Default | Purpose |
|---|---|---|
| `SHAPE_SHIFTER_ENVIRONMENT` | `development` | Runtime mode. Production requires trusted-proxy authentication and a bootstrap administrator. |
| `SHAPE_SHIFTER_APPLICATION_ROOT` | current directory | Base for relative paths. |
| `SHAPE_SHIFTER_API_V1_PREFIX` | `/api/v1` | API v1 route prefix. |
| `SHAPE_SHIFTER_PROJECTS_DIR` | `projects` | Project YAML and project-managed files. |
| `SHAPE_SHIFTER_GLOBAL_DATA_DIR` | `shared/shared-data` | Shared reference data. |
| `SHAPE_SHIFTER_GLOBAL_DATA_SOURCE_DIR` | `shared/data-sources` | Shared uploaded data sources. |
| `SHAPE_SHIFTER_GLOBAL_DATA_PROVIDER_DIR` | `shared/data-providers` | Curated provider-schema registry. Point it at `deployment/container/resources/data-providers` for local development; on a host, `sync-to-deploy` copies that directory to `~/container-data/shared/data-providers`. |
| `SHAPE_SHIFTER_LOG_DIR` | `logs` | Application logs. |
| `SHAPE_SHIFTER_LOG_LEVEL` | `INFO` | Loguru log level. |
| `SHAPE_SHIFTER_TRUSTED_PROXY_AUTH_ENABLED` | `false` | Require the identity forwarded by NGINX. |
| `SHAPE_SHIFTER_TRUSTED_PROXY_AUTH_HEADER` | `X-Authenticated-User` | Verified proxy identity header. |
| `SHAPE_SHIFTER_TRUSTED_PROXY_GROUPS_ENABLED` | `false` | Accept verified group IDs from the proxy. |
| `SHAPE_SHIFTER_TRUSTED_PROXY_GROUPS_HEADER` | `X-Authenticated-Groups` | Verified proxy group header. |
| `SHAPE_SHIFTER_AUTHORIZATION_DATABASE_PATH` | `state/authorization.sqlite3` | Authorization SQLite database. |
| `SHAPE_SHIFTER_AUTHORIZATION_BOOTSTRAP_ADMIN_PRINCIPALS` | `[]` | Initial administrator principal IDs; required in production. |
| `SHAPE_SHIFTER_AUTHORIZATION_MEMBERSHIP_LOOKUP_URL` | `null` | Trusted membership endpoint template. |
| `SHAPE_SHIFTER_AUTHORIZATION_MEMBERSHIP_PROVIDER` | `trusted-membership-provider` | Membership provider name recorded in reviews and audit events. |
| `SHAPE_SHIFTER_AUTHORIZATION_MEMBERSHIP_LOOKUP_TIMEOUT_SECONDS` | `5.0` | Membership lookup timeout. |
| `SHAPE_SHIFTER_ALLOWED_ORIGINS` | localhost origins | Explicit CORS origins for deployed UIs. |
| `SHAPE_SHIFTER_ALLOWED_ORIGIN_REGEX` | `null` | Optional controlled CORS pattern. |
| `SHAPE_SHIFTER_RECONCILIATION_SERVICE_URL` | `http://localhost:8000` | Reconciliation service base URL. |
| `SHAPE_SHIFTER_SIMS_SERVICE_URL` | `http://localhost:8000` | SEAD authority/SIMS service base URL. |
| `SHAPE_SHIFTER_AUTHORITY_SERVICE_TOKEN` | `null` | Token sent as `Authorization: Bearer` with every reconciliation and SIMS request. The Authority Service refuses requests without it. Not the contract registration token. |
| `SHAPE_SHIFTER_SIMS_CONTRACT_CALLER` | `shape-shifter` | Caller name sent as `X-SIMS-Caller` when registering provider-scope business-key contracts. |
| `SHAPE_SHIFTER_SIMS_CONTRACT_REGISTRATION_TOKEN` | `null` | Shared secret sent as `X-SIMS-Caller-Token`. It must match the SIMS caller entry. An unset value keeps contract registration closed, so Change Request runs stop before any identity work. |
| `SHAPE_SHIFTER_INGEST_TARGET_HOST` | `null` | Backend-selected PostgreSQL host for project-based Change Request generation; required when that helper is used. |
| `SHAPE_SHIFTER_INGEST_TARGET_PORT` | `5432` | Backend-selected PostgreSQL port for project-based Change Request generation. |
| `SHAPE_SHIFTER_INGEST_TARGET_DBNAME` | `null` | Backend-selected PostgreSQL database name; required when that helper is used. |
| `SHAPE_SHIFTER_INGEST_TARGET_USER` | `null` | Backend-selected PostgreSQL user; required when that helper is used. |
| `SHAPE_SHIFTER_INGEST_STAGING_TARGET_SCHEMA` | `null` | Schema that the `inline_staging` deploy strategy writes to; required for that strategy. Use `public` for SEAD, because target checks during generation read `public`. |
| `SHAPE_SHIFTER_INGEST_OUTPUT_DIR` | `null` | Writable root for generated Change Request bundles; required when that helper is used. Relative paths resolve under `SHAPE_SHIFTER_APPLICATION_ROOT`. |
| `SHAPE_SHIFTER_RESOLVER_ALLOWED_ENV_VARS` | `APPLICATION_ROOT`, `GLOBAL_DATA_DIR`, `GLOBAL_DATA_SOURCE_DIR`, `GLOBAL_TARGET_MODEL_DIR`, `SEAD_HOST`, `SEAD_PORT`, `SEAD_DBNAME`, `SEAD_USER`, `BUGS_CEP_MDB_FILE` | Comma-separated names of the environment variables that project and data source files may use; see [Variables in Project Files](#variables-in-project-files). |
| `SHAPE_SHIFTER_DATA_SOURCE_ALLOWED_ENV_VAR_PREFIXES` | `SEAD_,SHAPE_SHIFTER_` | Comma-separated prefixes. A data source that names a variable without one of these prefixes, and not in the list above, is refused. |
| `SHAPE_SHIFTER_ENABLE_FK_SUGGESTIONS` | `false` | Foreign-key candidate suggestions. |
| `SHAPE_SHIFTER_INGESTER_PATHS` | `['ingesters']` | Ingester module directories. |
| `SHAPE_SHIFTER_ENABLED_INGESTERS` | `null` | Enabled ingester keys; null means all discovered ingesters. |
| `SHAPE_SHIFTER_MATERIALIZATION_INLINE_THRESHOLD` | `20` | Row threshold for inline materialized data. |
| `SHAPE_SHIFTER_LINK_TRIAL_MAX_OUTPUT_ROWS` | `1,000,000` | Maximum estimated output rows for a foreign-key trial merge. Estimates above this limit return an incomplete result without totals or row details. |
| `SHAPE_SHIFTER_LINK_EXPERIMENT_MAX_MEMORY_MB` | `100` | Memory limit in MiB for one link experiment computation. Retained link inputs and the projected peak for input copies and materialized join output are compared against it before merging. Excess work fails with `ProjectedBudgetExceeded` and no totals or row details. The estimate is per computation, so it does not bound the memory of simultaneous requests. |
| `SHAPE_SHIFTER_LINK_TROUBLESHOOT_BROWSE_ROW_CAP` | `25,000` | Maximum affected source rows browsable in one Link Troubleshooter result set. Affected rows are loaded in pages, and a result whose count exceeds the cap reports that only the first rows are browsable. The integrity troubleshooter does not use this cap; it returns every unmatched value and every local row of a selected value. |
| `SHAPE_SHIFTER_ADVISOR_BASE_URL` | `null` | Address of the Advisor's model server, including the version path such as `/v1`. The server must have an OpenAI-compatible API. The Advisor is off until this and the model name are set; see [Set up the AI Project Advisor](#set-up-the-ai-project-advisor). |
| `SHAPE_SHIFTER_ADVISOR_MODEL` | `null` | Name of the model, as the model server knows it. |
| `SHAPE_SHIFTER_ADVISOR_API_KEY` | `null` | Key for the model server. Leave it empty when the server does not need one. |
| `SHAPE_SHIFTER_ADVISOR_REASONING_EFFORT` | `low` | How much the model reasons before it answers: `none`, `low`, `medium`, `high`, or `max`. The model server may support only some of these. |
| `SHAPE_SHIFTER_ADVISOR_MAX_CONCURRENT_QUESTIONS` | `2` | Number of questions answered at the same time. Other questions wait. |
| `SHAPE_SHIFTER_ADVISOR_TIMEOUT_SECONDS` | `180` | Time limit for one question, not counting the time it waits for others. |

Set `SEAD_HOST`, `SEAD_PORT`, `SEAD_DBNAME`, and `SEAD_USER` through the project
data-source configuration when required. Keep PostgreSQL passwords in the password file, not in project YAML or
`backend.env`; see [PostgreSQL Passwords](#postgresql-passwords).
Project-based Change Request generation uses the separate `SHAPE_SHIFTER_INGEST_TARGET_*`
values above; add a matching host, port, database, and user entry to the deployment
user's PostgreSQL password file. The helper does not take its target connection or
output directory from project YAML or request data. Configure `SHAPE_SHIFTER_INGEST_OUTPUT_DIR`
to a writable location for the generated deploy bundles before enabling that workflow.
`VITE_*` values are build-time settings in `~/config/deployment.env` and require
a new image build.

### PostgreSQL Passwords

Shape Shifter reads PostgreSQL passwords only from the password file. In the container deployment this is
`~/config/.pgpass/.pgpass`; the command-line tool uses `~/.pgpass` of the user who runs it. A `password` in a project
or data source file is not used. The file needs mode `600`, and has one line for each connection:

```text
hostname:port:database:username:password
```

Host, port, database and user must be the same as in the data source. `*` matches any value.

Shape Shifter checks the connection values of every PostgreSQL connection, and refuses others with
`Invalid database connection value`:

| Value | Allowed |
|---|---|
| Host | Letters, digits, `.`, `_` and `-`. IPv6 addresses and socket paths are not supported |
| User and database | Letters, digits, `.`, `_`, `$` and `-` |
| Port | 1–65535 |

### Variables in Project Files

Project files can contain `${NAME}`. The server replaces only the names in `SHAPE_SHIFTER_RESOLVER_ALLOWED_ENV_VARS`;
all others become empty text, so that a project cannot read a secret from the server's environment. To approve one more
variable, set the option to the complete list, because it replaces the default. Never add a variable that holds a
password or token.

### Set Up the SIMS Integration

A SEAD Change Request run registers the project's business keys with SIMS before any identity work. SIMS
accepts the registration only when both services hold the same secret. Nothing issues the secret: generate it
yourself, once per SIMS instance.

The integration uses two different secrets. Do not use one value for both:

| Secret | Shape Shifter setting | Authority Service setting | Used for |
|---|---|---|---|
| Service token | `SHAPE_SHIFTER_AUTHORITY_SERVICE_TOKEN` | `API_TOKEN_SHA256_SHAPE_SHIFTER`, which holds only its hash | Every reconciliation and SIMS request |
| Registration secret | `SHAPE_SHIFTER_SIMS_CONTRACT_REGISTRATION_TOKEN` | `SIMS_CONTRACT_REGISTRATION_TOKEN`, which holds the same value | Registering business keys |

Set up the service token first, as the Shape Shifter deployment account. Generate it, add it to
`~/config/backend.env`, and give only the printed hash to the Authority Service operator. "Caller Access" in
the Authority Service operations guide describes the operator's part and how to replace or revoke a token.

```bash
TOKEN=$(openssl rand -hex 32)
chmod 600 ~/config/backend.env
sed -i '/^SHAPE_SHIFTER_AUTHORITY_SERVICE_TOKEN=/d' ~/config/backend.env
echo "SHAPE_SHIFTER_AUTHORITY_SERVICE_TOKEN=$TOKEN" >> ~/config/backend.env
printf %s "$TOKEN" | sha256sum    # give this hash to the operator
unset TOKEN
```

Shape Shifter connects directly to the Authority Service. It does not follow redirects, and it ignores `HTTP_PROXY`,
`HTTPS_PROXY`, `ALL_PROXY`, `SSL_CERT_FILE` and `SSL_CERT_DIR` for these requests.

An Authority Service release without caller authentication ignores the token. Then set up the registration
secret:

1. Generate the secret:

   ```bash
   openssl rand -hex 32
   ```

2. In the SIMS deployment, add it to `~/container/.env`. The variable has **no** `SHAPE_SHIFTER_` prefix:

   ```bash
   SIMS_CONTRACT_REGISTRATION_TOKEN=<secret>
   ```

3. In the mounted SIMS configuration, `~/container/config/config.yml`, check that the caller is listed under
   `identity`. A deployed configuration file that predates this entry is not updated automatically.

   ```yaml
   identity:
     policy_file: config/identity_policy.yml
     contract_registration:
       callers:
         - name: "shape-shifter"
           token: "${SIMS_CONTRACT_REGISTRATION_TOKEN}"
           scope_prefixes:
             - "provider://"
   ```

4. In the Shape Shifter deployment, add the same secret to `~/config/backend.env`, with the prefix, and set the
   SIMS address:

   ```bash
   SHAPE_SHIFTER_SIMS_CONTRACT_REGISTRATION_TOKEN=<secret>
   SHAPE_SHIFTER_SIMS_SERVICE_URL=<SIMS base URL, as reachable from the Shape Shifter container>
   ```

5. Run `make restart` in `~/container` for **both** deployments. Environment files and `config.yml` are read
   only when a container starts.

6. Check what SIMS has loaded. The request uses a dummy token and a scope that no caller may write, so it
   changes nothing. Run it as the Shape Shifter deployment account, so that it can read the service token:

   ```bash
   TOKEN=$(sed -n 's/^SHAPE_SHIFTER_AUTHORITY_SERVICE_TOKEN=//p' ~/config/backend.env)
   curl -sS -X POST '<SIMS base URL>/identity/scope-contracts' \
     -H @<(printf 'Authorization: Bearer %s' "$TOKEN") \
     -H 'Content-Type: application/json' \
     -H 'X-SIMS-Caller: shape-shifter' -H 'X-SIMS-Caller-Token: settings-check' \
     -d '{"scope_name":"sead://settings-check","entities":[{"entity_type":"check","business_keys":["none"]}]}'
   ```

   | `detail` in the response | Meaning |
   |---|---|
   | `A valid bearer token is required` | The service token is missing or unknown to the Authority Service. |
   | `The caller is not allowed to use this operation` | The token belongs to a caller without the `sims.contracts.register` grant. |
   | `... supplied an invalid registration token` | Expected. SIMS has the caller and a token. |
   | `Caller 'shape-shifter' has no registration token configured` | Step 2 is missing or misnamed, or SIMS was not restarted. |
   | `No contract registration callers are configured; registration is disabled` | Step 3 is missing, or SIMS was not restarted. |

   This does not compare the two secrets. A change request that stops with `supplied an invalid registration token`
   means that `SHAPE_SHIFTER_SIMS_CONTRACT_REGISTRATION_TOKEN` is missing, misnamed, or different from the SIMS
   value, or that Shape Shifter was not restarted.

A change request also needs the `SHAPE_SHIFTER_INGEST_*` settings listed above.

### Change Request Dry Runs

A dry run writes its files to `output/dry-runs/<UTC time>/` in the project folder, under
`SHAPE_SHIFTER_PROJECTS_DIR`. It does not contact SIMS and does not need
`SHAPE_SHIFTER_INGEST_OUTPUT_DIR`. It needs the `SHAPE_SHIFTER_INGEST_TARGET_*` settings, because it
reads SEAD for the checks that do not involve new IDs.

The application does not delete dry runs, and copying a project also copies them. Delete old folders under
`output/dry-runs/` by hand when they are no longer needed.

Never deploy a Change Request from a dry run. Its deploy file stops with the error `This change request is
from a dry run`, and its `manifest.json` contains `"dry_run": true`.

### Provider-Scope Key Contract Conflicts

A SEAD Change Request run registers the saved project's ordered `entities.*.keys`
lists with SIMS for the provider scope before any identity work, and it registers
only the entity types in that run's resolve request. SIMS keeps one contract per
scope and entity type. An exact ordered match continues the run; a different key
list or order returns HTTP 409 and the run blocks every planned row before it
sends identity work.

The next run reports that conflict, not the project save, because saves no longer
lock `keys` or compare them with other projects. To inspect what is registered:

```bash
curl -sS -H @<(printf 'Authorization: Bearer %s' "$TOKEN") \
  'http://localhost:8000/identity/scope-contracts?scope_name=provider://mal/test-pilot'
```

The request needs the token of a caller with the `sims.contracts.read` grant. No caller has it
by default, and Shape Shifter does not need it; ask the Authority Service operator to grant it for the check. Replace `mal/test-pilot` with the project's `metadata.data_provider_code` and
`metadata.provider_schema` values. Then choose one remediation:

- **Restore the registered keys.** Revert `entities.*.keys` to the key list and
  order the contract holds, then save the project and rerun the Change Request.
  Use this when the edit was accidental or when the registered contract is still
  the approved one.
- **Use a new scope.** When the new keys are the approved contract, request a new
  `metadata.provider_schema` value in the reviewed provider registry, point the
  project at that pair, and rerun. The new pair resolves to a new scope, which
  takes its own contract, so the old scope keeps its registered keys.

SIMS exposes no update or retire call for a registered contract, so a key change
on a shared provider scope always uses one of these two paths. Publishing or
rolling back a project file does not change the contract.

### Set Up the AI Project Advisor

The Advisor is a chat on the project page that answers questions about the project. It sends project content,
including rows of data, to one language model server. When it is on, everyone who can read a project can ask about
it. There is no separate permission.

Use only a trusted, self-hosted model server. Sending project content to an external provider needs a separate
decision; see [Data Protection](./proposals/SHAPESHIFTER_PROJECT_AI_ADVISOR/SHAPESHIFTER_PROJECT_AI_ADVISOR.md#data-protection)
in the proposal. Use HTTPS if the server offers it. With plain HTTP, anyone who can watch the network traffic can
read the content.

To turn the Advisor on:

1. Set the address and the model name in `~/config/backend.env`, and the key if the server needs one:

   ```bash
   SHAPE_SHIFTER_ADVISOR_BASE_URL=<model server URL, including the version path>
   SHAPE_SHIFTER_ADVISOR_MODEL=<model name>
   SHAPE_SHIFTER_ADVISOR_API_KEY=<key, or empty>
   ```

2. Run `make restart` in `~/container`.

3. Send a test request from inside the container. It uses the same settings as the chat and sends no project
   content:

   ```bash
   podman exec -i shape-shifter python - <<'PY'
   from backend.app.services.advisor.agent import build_agent
   print(build_agent().run_sync("Reply with the word OK.").output)
   PY
   ```

   A reply means that the container reaches the server and that the server accepts the settings. Some servers
   accept any model name or key, so check those two values yourself. Without a reply, the last line of the output
   names the problem.

4. Open a project and check that the **Advisor** button is shown in the header.

To turn it off, empty the address or the model name and run `make restart`. The buttons are then hidden, and the
API refuses questions with HTTP 503.

**What is sent.** Each question sends its own text, the validation message or entity that the user has selected,
and the names, types, and dependencies of the project's entities. It also sends what the Advisor reads to answer it:

- the saved YAML of entities, with at most 20 rows of fixed values for each list
- previews of entities: the columns, the number of rows, and at most the first 20 rows, with each value cut at 200
  characters
- the results of checks
- the diagnosis of link warnings: the number of rows affected and, for each warning, at most 20 key values without a match
  and 20 with several matches
- the code of Shape Shifter's own checks, which contains no project content
- the results of checking a change to an entity: errors, warnings, the number of rows, and what was not checked
- target entities: the columns, links, and identity settings in the project's target model
- sections of the Shape Shifter documentation

Previews and diagnoses contain source data, and validation messages and check results can contain values from it.

Credentials that Shape Shifter recognizes, such as `password` fields and passwords in connection URLs, are
removed. This includes preview columns with such a name. A password in a column with an ordinary name, such as
`note`, is not recognized. Values of environment variables that projects may use are replaced by their names, except
values that are shorter than four characters or contain only digits, such as a port number. Requests go directly to
the configured address: Shape Shifter ignores proxy variables and does not follow redirects.

**What is kept.** Conversations are held in memory only. They are removed two hours after the last question, and a
restart removes all of them and stops running questions. The log gets one `Advisor question` entry for each
question, with its duration, tool names, token counts, and the type of an error. It does not contain the question,
the selected validation message, or the answer.

| Message in the chat | What to check |
|---|---|
| `The model service is not available. Try again later.` | Repeat step 3. The address, model name, or key is wrong, or the container cannot reach the server. |
| `The Advisor took too long. Ask a narrower question.` | If this happens often, check the load on the model server or raise `SHAPE_SHIFTER_ADVISOR_TIMEOUT_SECONDS`. |
| `The conversation is too long for the model. Start a new chat or ask a narrower question.` | The earlier messages and what the Advisor read no longer fit in the model. If this happens often, use a model or server setting that allows more text. |
| `The Advisor could not answer this question.` | Find the error type in the `Advisor question` log entry. The server can reject a request because it does not support the configured reasoning effort. Some servers also report a conversation that is too long in a way that Shape Shifter does not recognize. In that case, a new chat helps. |

### NGINX Group Header

Group grants match the group IDs the backend receives from the trusted proxy. A site that authenticates with `auth_basic` has no group claim of its own, so NGINX derives the header from the authenticated user name and a membership file.

Create the membership directory and file on the proxy host:

```bash
sudo mkdir -p /etc/nginx/authz/groups.d
sudo tee /etc/nginx/authz/groups.d/shape-shifter.conf >/dev/null <<'EOF'
roger    sead-admins;
riia     strucke-editors,riia-projects;
EOF
```

One line per member: the htpasswd user name, then the group IDs, separated by commas and ending with a semicolon. Group IDs are case-sensitive and must match the IDs used in group grants. A user with no line receives no groups; a missing directory or no matching file is accepted, so the header stays empty until members are added and the site still starts.

The site configuration maps the user name to the header and forwards it:

```nginx
map $remote_user $authz_groups {
    default "";
    include /etc/nginx/authz/groups.d/*.conf;
}

location / {
    # ...
    proxy_set_header X-Authenticated-Groups $authz_groups;
}
```

`deployment/container-host/deploy/nginx-shape-shifter.conf.template` and the site files under `deployment/container/resources/` already contain both blocks. Enable the header on the backend in `~/config/backend.env`:

```bash
SHAPE_SHIFTER_TRUSTED_PROXY_GROUPS_ENABLED=true
SHAPE_SHIFTER_TRUSTED_PROXY_GROUPS_HEADER=X-Authenticated-Groups
```

Check the configuration and reload NGINX after any membership change:

```bash
sudo nginx -t && sudo systemctl reload nginx
```

Notes:

- `proxy_set_header` replaces any header the client sent, so a caller cannot assert its own groups. A user without a membership line receives no groups, and grants that require a group stop matching.
- Membership lives in this file, so a change takes effect on reload and is not recorded in the authorization audit log. Review membership from this file.
- `list-grants --effective` expands group members only when `SHAPE_SHIFTER_AUTHORIZATION_MEMBERSHIP_LOOKUP_URL` points at a membership endpoint. NGINX does not provide one, so grant reviews on a Basic-auth site read membership from this file.
- Group subjects cannot hold `owner`; keep a named principal as the project owner.

### Proxy Secret

With trusted-proxy sign-in, NGINX adds a secret in the `X-Proxy-Secret` header,
and the backend rejects a request without it before reading the user or group
headers. In production the application does not start without the secret file.

Set it up in this order. The files and commands are described in
[Create the proxy secret](../deployment/container-host/README.md#create-the-proxy-secret).

1. Create the secret for the site with `bootstrap-proxy-secret.sh`.
2. Make sure the NGINX site includes the generated file, then test and reload
   NGINX. A backend without the check ignores the header, so this step is safe to
   do first.
3. When upgrading, update the deployment files in `~/container` as well as the
   image. A rebuild alone does not add the secret mount.
4. Run `make restart`. It checks for the secret before it stops the container.

If every request returns `401`:

- The log line `Rejected a request without a valid proxy secret` means NGINX
  sent no secret or another one. Check the include, reload NGINX and recreate the
  container.
- Without that line, the sign-in header is missing; check the NGINX
  authentication settings.

## Data Layout And Backups

`deployment/container/podman-compose.yml` mounts the following paths. Runtime configuration
comes from `CONFIG_DIR` and every mutable path from `CONTAINER_DATA_DIR`:

| Host path | Container path | Contents |
|---|---|---|
| `projects/` | `/app/projects/` | Project YAML files and project-local data. |
| `shared/` | `/app/shared/` | Shared reference data and data sources. |
| `logs/` | `/app/logs/` | Rotated application logs. |
| `output/` | `/app/output/` | Execution output. |
| `backups/` | `/app/backups/` | Pre-save project backups. |
| `state/` | `/app/state/` | Authorization SQLite database. |
| `CONFIG_DIR/backend.env` | service `env_file` | Runtime settings. |
| `CONFIG_DIR/.pgpass/.pgpass` | `/app/.pgpass:ro` | PostgreSQL credentials. |

The setup script also creates `tmp/` for disposable processing files. It writes
the runtime settings and the PostgreSQL credentials into `CONFIG_DIR`, never into
the checkout, and leaves existing files alone. Keep `backend.env` and
`.pgpass/.pgpass` readable only by the deployment user, and keep `CONFIG_DIR` at
mode `700`; the authorization inputs in the same directory hold credentials and
are not mounted into the container. The authorization database is single-host
state; do not place it on a shared network filesystem or use it from multiple
application hosts.

Project saves create timestamped YAML backups before writing. Loading a project does not modify its file. Copy project backups to operator-controlled storage and retain the release, project, and backup identifiers together. Restore a project only while following the normal review and validation process.

For authorization administration, use `~/container/scripts/authorization.sh` from the deployment user's `~/container` directory. The wrapper runs the tested CLI inside the deployed image and uses the persistent authorization database; do not edit SQLite directly because direct edits bypass audit records and final-owner protections.

Use these commands for routine review and backup:

```bash
./scripts/authorization.sh list-grants --json
./scripts/authorization.sh list-application-roles --json
./scripts/authorization.sh list-audit-events --json
./scripts/authorization.sh integrity-check
./scripts/authorization.sh backup
./scripts/authorization.sh export-state authorization-state.yaml
```

`export-state` writes the complete authorization state, including resource UUIDs,
child resources, inactive generations, and every deployment role, and
`import-state` replaces the stored records with that snapshot:

```bash
./scripts/authorization.sh export-state authorization-state.yaml
./scripts/authorization.sh import-state authorization-state.yaml --yes
```

A YAML snapshot is sorted and uses ISO timestamps, so it diffs cleanly and can be
committed to version control. Audit events are excluded unless `--include-audit`
is given; a restore from a snapshot without them keeps the existing history.
Use `--dry-run` to validate a snapshot before applying it. The `backup` and
`restore` pair remains the lossless binary backup for recovery, while
`export-state` is the reviewable text form. See
[AUTHORIZATION.md](AUTHORIZATION.md#snapshots-and-restores) for the full record
set and validation rules.

A snapshot is also the supported way to change many role and grant records at
once: export, edit the file, review the `--dry-run` difference, then import it. A
restore replaces every stored record, so it also removes the authorization record
of any project created after the export. Back up and export a baseline first.
`import-state --dry-run` lists each record the snapshot would add, remove, or
change, and the import is refused when the result would leave no administrator or
an active project without an owner. Accept that deliberately with
`--allow-no-admin` or `--allow-unowned-project`. After the import, export again
and compare the records with the file that was applied. The step-by-step
procedure is in
[AUTHORIZATION.md](AUTHORIZATION.md#editing-a-snapshot-by-hand). For one or two
records, use the individual `grant`, `revoke`, `grant-application-role`, and
`revoke-application-role` commands instead.

Backups are written to the persistent `backups/` directory with a timestamped
filename. Restore a backup by filename only:

```bash
./scripts/authorization.sh restore authorization-20260916-120000.sqlite3
```

Restore stops the application, restores the database in a one-shot container,
runs an integrity check, and starts the application only when both operations
succeed. If restore or validation fails, the application remains stopped for
operator review. After a successful restore, reconcile the reviewed
authorization manifest before reopening access.

## Release, Verification, And Rollback

The release workflow creates version tags and release notes but does not build or deploy images. An operator selects a branch or release tag in `~/config/deployment.env`, runs `make build`, and restarts with `make restart`. Record the source ref, image digest, authorization database backup, manifest revision, and rollback owner in the deployment record.

After deployment:

```bash
make status
make healthcheck
make logs
curl -sf http://localhost:8012/api/v1/health
```

Confirm the UI loads, the project list is available, API documentation is reachable through the authenticated proxy, and an administrator, project owner, and ungranted principal receive the expected authorization results. Check the image revision label when source identity is uncertain:

```bash
podman inspect shape-shifter --format '{{index .Config.Labels "org.opencontainers.image.revision"}}'
```

### Runtime verification ownership

SEAD operations is responsible for checks of host exposure, deployed container
configuration, database access, credentials, logs, proxy identity, application
grants, and recovery. Shape Shifter no longer ships scripts for these checks.

The [SEAD Runtime Verification Handoff](./proposals/done/CONTAINER_SETUP_SIMPLIFICATION/OPERATIONS_VERIFICATION_HANDOFF.md)
states the required outcomes without selecting tools or procedures. It is a
requirements document, not an operating procedure; use the checks and
procedures established by SEAD operations for each environment.

To update an environment's deployment files, sync the reviewed tree from a repository checkout and restart the service:

```bash
deployment/container-host/deploy/sync-to-deploy USER
systemctl --user -M USER@ restart shape-shifter
```

`sync-to-deploy` replaces only the files under `~/container` and the provider registry and shared target models in `~/container-data/shared`, and reinstalls the systemd unit. Registry changes take effect at once, without a restart. The command is refused if it would remove a provider or schema that a project uses, unless you add `--force`. It also copies the shared target models, but only if the running application can read them; see [Shared target models](../deployment/container/DEPLOYMENT.md#shared-target-models). The command does not change `GIT_REF` or `IMAGE_NAME`, so rebuild or select the application image separately with `make build` and `make restart` when the update also requires a different image. Because the manual layout keeps no previous version on the host, roll back by syncing a checkout at an earlier commit. Keep the current authorization database unless a rollback explicitly requires restoring its recorded state. Re-run health, UI, authorization, and project-read checks after any update, and see [Place the deployment files](../deployment/container/DEPLOYMENT.md#place-the-deployment-files) for the full workflow.

## Observability And References

Application logs are written under `logs/`, rotate at the configured size, and are retained according to `SHAPE_SHIFTER_LOG_RETENTION`. Only users with the `admin` role can view or download them in the application (see [AUTHORIZATION.md](AUTHORIZATION.md)). Tracebacks include the stack and error message, but not variable values. Fixed-entity load normalizations produce warning logs and a UI banner; inspect the listed entity, row, and column before saving normalized values. No alerting infrastructure is currently configured.

- [deployment/container/README.md](../deployment/container/README.md): Podman setup, configuration, lifecycle, and diagnostics.
- [deployment/container/DEPLOYMENT.md](../deployment/container/DEPLOYMENT.md): deployment hosts, multiple environments, NGINX, systemd, and updates.
- [DEVELOPMENT.md](DEVELOPMENT.md): local development and contributor workflow.
- [DESIGN.md](DESIGN.md): architecture and single-worker rationale.
- [DATA_PROVIDER_SUBMISSION_LIFECYCLE.md](DATA_PROVIDER_SUBMISSION_LIFECYCLE.md): provider-submission lifecycle policy.
- [AGENTS.md](../AGENTS.md): repository commands and architecture rules.
