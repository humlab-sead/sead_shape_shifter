# Shape Shifter Podman Deployment

Deployment files for running Shape Shifter as a rootless Podman container. The
container serves the FastAPI backend and the built Vue 3 frontend on one port
(default `8012`). This directory is also the standalone build context used on
deployment hosts, so it carries everything the build needs.

## Prerequisites

- Linux with Podman 4.0 or later and `podman-compose`
- systemd user services, with lingering enabled for the deployment user
- A dedicated user account per environment
- `make`, `curl` and `tar` on the host

```bash
sudo apt-get update && sudo apt-get install -y podman podman-compose make curl
sudo loginctl enable-linger <deployment-user>
```

## Layout

Each environment has three sibling directories in the deployment user's home:

```text
~/container/            # deployment files (manual copy or sync of this tree)
├── .env.example        # tracked template for deployment.env
├── Makefile            # build, lifecycle, diagnostic and service targets
├── podman-compose.yml  # service definition
├── Containerfile       # image build
├── scripts/            # build, setup, lifecycle and deploy helpers
├── service/            # systemd user unit
└── resources/          # generic templates: backend.env, .pgpass, authorization.env, NGINX vhosts

~/config/               # environment configuration, outside ~/container
├── deployment.env      # image, ref, port, compose name, path overrides
├── backend.env         # runtime environment for the container (chmod 600)
├── authorization.env   # authorization bootstrap credentials and rosters (chmod 600)
├── authorization-manifest.yaml  # approved authorization policy (chmod 600)
├── groups.d/shape-shifter.conf  # NGINX group membership (chmod 600)
└── .pgpass/.pgpass     # PostgreSQL credentials (chmod 600)

~/container-data/       # mutable runtime data
├── projects/  shared/  logs/  output/  backups/  tmp/
└── state/              # authorization SQLite database
```

`CONFIG_DIR` defaults to `~/config` and `DATA_DIR` to `~/container-data`. The
Makefile resolves both and exports `CONFIG_DIR` and `CONTAINER_DATA_DIR`, so
`podman-compose.yml` reads `backend.env` and the read-only `.pgpass` from
`CONFIG_DIR` and every mutable mount from `CONTAINER_DATA_DIR`.

`~/container` holds only deployment files, so refreshing it never touches the
live configuration in `~/config` or the runtime data in `~/container-data`.

## Quick Start

Run these as the deployment user from `~/container`:

```bash
make setup                # create ~/config, ~/container-data and the templates
nano ~/config/deployment.env   # image, branch, port and frontend build arguments
nano ~/config/backend.env      # runtime settings
make build && make restart     # rebuild the image and recreate the running container
make healthcheck
```

`make setup` never overwrites an existing configuration file, and it reports the
authorization inputs that must be provisioned by hand before the authorization
bootstrap runs. See [Authorization inputs](DEPLOYMENT.md#authorization-inputs).

Use `make build && make restart` when rebuilding a running deployment so the
container is recreated with the newly built image.

The application is available at `http://localhost:8012/`. Set a different host
port when several environments share a host:

```bash
HOST_PORT=8013 make up
```

## Common Commands

| Command                  | Purpose                                             |
|--------------------------|-----------------------------------------------------|
| `make setup`             | Create `~/config`, the data directories and the template files |
| `make build`             | Build the image from GitHub (`GIT_REF`, `GIT_REPO`)  |
| `make build-local`       | Build the image from the local repository checkout   |
| `make up` / `make down`  | Start / stop the container                          |
| `make restart`           | Restart the container                               |
| `make logs`              | Follow container logs                               |
| `make status`            | Show container status and health                    |
| `make shell`             | Open a shell in the container                       |
| `make healthcheck`       | Check the health endpoint                           |
| `make validate`          | Validate Podman, the compose file, `~/config` and `~/container-data` |
| `make test`              | Build, start and check the endpoints                |
| `make backup`            | Back up data, configuration and state               |
| `make git-history`       | Record one git snapshot of the home directory       |
| `make git-history-install` | Install and enable the snapshot timer             |

Run `make help` for the complete list.

## Git History Snapshots

The deployment home directory can be a local git repository that records
configuration, the deployed release files, project sources and shared data.
A systemd user timer runs `scripts/git-history.sh` every 15 minutes after the
previous run finishes.

```bash
make git-history DRY_RUN=1   # report what would be recorded, write nothing
make git-history             # record one snapshot now
make git-history-install     # install and enable the timer
make git-history-status      # next run and last result
make git-history-logs        # follow the journal
```

One run creates at most one commit per project directory, one commit for
`~/config`, `~/container`, `~/container-data/shared` and
`~/container-data/state`, and one commit for everything else. Paths without
changes are skipped, so an idle run writes nothing. Each commit records the
operation, the recorded scope, a run id, the host and the user.

What stays out of history: the application's own `backups/` snapshots, derived
`materialized/` and `outputs/` directories, `archived/` project zips, logs and
temporary files, and the binary authorization database. The run refuses to
record while any of those paths is still not ignored, so a mistake in
`.gitignore` fails loudly instead of adding thousands of files.

The repository is local only. `~/config` holds deployment credentials, so a
configured git remote stops the run unless `GIT_HISTORY_ALLOW_REMOTE=1` is set.
This history complements `make backup`: the archive keeps a dated full copy, the
git repository keeps the change history and per-file recovery.

## Configuration

Configuration lives in the sibling `~/config` directory, not in `~/container`.
`deployment.env` holds the deployment defaults shared by the Makefile,
the scripts and the compose file. `backend.env` holds the runtime settings the
container reads on every start. `authorization.env`, the manifest and the group
file hold the authorization inputs.

### Deployment defaults: `~/config/deployment.env`

`make setup` copies `.env.example` to `~/config/deployment.env` when that file
is absent. Edit the deployed copy rather than the scripts or the Makefile. It
sets the image, the git repository and branch, the host port, the configuration
and data path overrides, the compose project name, the container name, and the
frontend build arguments.

Values resolve with this precedence, highest first:

1. command line — `make IMAGE_NAME=shape-shifter:dev up`
2. environment — `IMAGE_NAME=shape-shifter:dev make up`
3. `~/config/deployment.env`
4. the fallbacks built into the Makefile

A relative `CONFIG_DIR` or `DATA_DIR` value names a path under the deployment
user's home, so `DATA_DIR=container-data` and `DATA_DIR=./container-data` both
mean `~/container-data`; an absolute value is used unchanged. Relative values
resolve from the user's home rather than from `~/container`, so the deployment
directory is never used for configuration or data. Explicit overrides exist for
tests and alternate layouts:
`make CONFIG_DIR=/tmp/shape-config DATA_DIR=/tmp/shape-data config`.

`make build` names the image after `IMAGE_NAME`. When `IMAGE_NAME` has no tag or
the tag `latest`, the tag comes from the git ref instead, so `GIT_REF=dev`
produces `shape-shifter:dev`. Set `IMAGE_NAME` to the tag you build: `make up`
starts `IMAGE_NAME`, not the image that was just built, and `make build` warns
when the two differ. `GIT_REF` accepts a branch or a release tag. A build from a
release tag such as `v2.11.0` is always also tagged `shape-shifter:v2.11.0`, even
when `IMAGE_NAME` names another tag, so the release image stays available when a
later build reuses that other tag.

`~/config/deployment.env` is never tracked by git, and
`deployment/container/.env.example` is tracked and holds the defaults. There is
no fallback to `deployment/container/.env` or `container-data/backend.env`;
those paths are retired.

### Image identity

Each build labels the image with the source commit
(`org.opencontainers.image.revision`), the ref, the repository and the build
date, and prints the commit and the image digest when it finishes. Check which
source a running container came from with:

```bash
podman inspect shape-shifter --format '{{index .Config.Labels "org.opencontainers.image.revision"}}'
```

A build from a GitHub ref records that ref commit. A `make build-local` build
records the checkout commit, and appends `-dirty` when the checkout has
uncommitted changes, because the commit alone would not describe the image.

### Runtime configuration: `~/config/backend.env`

Runtime configuration lives in `~/config/backend.env`. It is mounted as the
service `env_file`, so editing it only needs `make restart`.

Production settings raised by the backend configuration:

- `SHAPE_SHIFTER_ENVIRONMENT=production` requires
  `SHAPE_SHIFTER_TRUSTED_PROXY_AUTH_ENABLED=true` and a non-empty
  `SHAPE_SHIFTER_AUTHORIZATION_BOOTSTRAP_ADMIN_PRINCIPALS`.
- The reverse proxy must send the authenticated username in the
  `X-Authenticated-User` header (see
  `deployment/container-host/deploy/nginx-shape-shifter.conf.template`).

Keep `backend.env` and `.pgpass/.pgpass` readable only by the deployment user:

```bash
chmod 600 ~/config/backend.env ~/config/.pgpass/.pgpass
```

`~/config` itself is mode `700` and owned by the deployment user, which covers
`authorization.env`, the manifest, and the group file as well. None of those are
mounted into the container.

### Rootless ownership

The compose service uses `userns_mode: "keep-id"`, which maps the deployment
user to the same UID/GID inside the container. `scripts/build.sh` passes
`USER_UID`/`USER_GID` from `id -u`/`id -g`, so the non-root container user owns
the bind-mounted data directories.

### Frontend build variables

`VITE_*` values are compiled into the JavaScript bundle and therefore require a
rebuild. They come from `~/config/deployment.env` and reach the build as
arguments (see `podman-compose.yml` and `Containerfile`); they are not read from
`backend.env`.

## Deployment File Delivery (Deprecated Release Flow)

Environments keep a manual copy of this `deployment/container/` tree in the
deployment user's `~/container`, refreshed with
`deployment/container-host/deploy/sync-to-deploy` and rebuilt with `make build`.
See [DEPLOYMENT.md](DEPLOYMENT.md#place-the-deployment-files) for the workflow.

The earlier delivery flow is retired:

- The `shape-shifter-container-release` host manager and its
  `container-vX.Y.Z` GitHub Release archives are no longer installed or used.
  `deployment/container-host/deploy/manage_container_release.sh` remains in the
  repository only as a reference for the archive-verification logic.
- The `container-release` workflow still publishes `container-vX.Y.Z` tags on
  the `container-release` branch, but no environment consumes them.

The planned replacement is CI-built images published to GHCR and pulled by
digest, described in
[docs/proposals/GHCR_IMAGE_RELEASE.md](../../docs/proposals/GHCR_IMAGE_RELEASE.md).
Until then, the manual copy flow above is the supported path.

## Documentation

- [DEPLOYMENT.md](DEPLOYMENT.md): initial deployment, multiple environments, NGINX and systemd.
- `make status`, `make healthcheck` and `make logs` are the first diagnostic steps.

**Podman:** 4.0+ (built and tested with 5.7)
**Platform:** Linux with systemd
