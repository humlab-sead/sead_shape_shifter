# Task Plan: Cutover Phase 7 — Enable Allocation

## Phase Summary

**Phase:** Phase 7: Enable Allocation, from the [cutover phase plan](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md#phase-7-enable-allocation).

**Goal:** Let SIMS allocate tracked IDs for real change requests, and prove it with one deployed change request.

**Readiness:** Validated. The phase plan marks phase 7 ready, and `D15` decides the operations.

**Start conditions:**

| Area | Can start when |
|---|---|
| 1. Policy file | the phase 3 release of `sead_authority_service` exists |
| 2. Running services | gate 3 has passed and Area 1 is released |
| 3. Test change request | the SQL is written; the rehearsal needs gate 6 |
| 4. Turn on allocation | gate 6 has passed, and Areas 1 to 3 are done |
| 5. Test change request on staging | Area 4 is done |

On 2026-12-19 gates 1 and 2 had passed.

**Sources:** [cutover proposal](SEAD_IDENTITY_CUTOVER.md) (`CUT`), "Staging and production" and Open Questions (`D15`); [identity lifecycle](IDENTITY_LIFECYCLE_AFTER_CUTOVER.md) (`LC`), "SIMS issues the IDs and UUIDs"; task plans for phase 3 ([Authority Service](SEAD_IDENTITY_CUTOVER_PHASE_3_AUTHORITY_SERVICE_TASK_PLAN.md), [Shape Shifter](SEAD_IDENTITY_CUTOVER_PHASE_3_TASK_PLAN.md)), [phase 4](SEAD_IDENTITY_CUTOVER_PHASE_4_TASK_PLAN.md), [phase 5](SEAD_IDENTITY_CUTOVER_PHASE_5_TASK_PLAN.md) and [phase 6](SEAD_IDENTITY_CUTOVER_PHASE_6_TASK_PLAN.md).

**Constraints:**

- Everything that writes to the identity database, `sead_staging` or a deployment account is done by the owner of gate 7, or by someone the owner has approved for that step. An agent prepares the files and commands.
- Use SIMS IDs from the rehearsal only on the disposable server. Never commit or release them: a real run gives other UUIDs.
- The test change request stays in staging, so it must be approved as real data. The sample type is approved in its issue.
- Do not change `auto_confirm` or `accept_uuid` in the policy. `D15` decides only the operations.
- Do not run a project delivery from Shape Shifter. Deliveries start in phase 8, with the project checklist.
- The three repositories are public. Do not write addresses, ports or user names of the database servers, or passwords, into them. Placeholders such as `<host>` below are left for that reason.
- If the repository, a service or a result contradicts this plan, stop and report it. Do not redesign.

**Acceptance criteria:**

1. [x] `PH7-AC-1` (from `CUT P-AC-3`) A test change request that used live SIMS allocation is deployed, and the coverage check is clean afterwards.
2. [x] `PH7-AC-2` (from `LC P-AC-1`) The test change request inserts no tracked row with an ID or UUID that SIMS did not issue.
3. [x] `PH7-AC-3` (from `CUT P-AC-6`) Before the test change request is deployed, the identity policy check against `GET /identity/capabilities` on the running service reports no difference from the target model or `D15`.

## Repository Findings

**Repository basis:** planned on 2026-12-19.

- `sead_authority_service`: `d5c7a2f` on `dev`. Uncommitted documentation changes for `T5.1` of phase 3 were considered. Latest release v2.1.0.
- `sead_shape_shifter`: `3d284022` on `dev`, with uncommitted changes to the cutover documents, among them new task plans for phases 5 and 6. Latest release v2.13.1.
- `sead_change_control`: `3d592bc` on `dev`, v1.26.1, and the test change request in draft pull request #523.
- The running services were read through their local ports, and `sead_staging` with the read-only role. Production and the identity database were not read.

### Policy

| Source | Finding | Planning implication |
|---|---|---|
| `config/identity_policy.yml`, `src/scripts/check_identity_policy.py` | The file has 73 entries and passes the check. With `--cutover-operations` it has 65 differences from `D15`: the 61 entries that phase 3 added, and `taxa`, `method`, `data_type` and `unit`. | `T1.1` changes 126 values from `false` to `true`. Tried on a scratch copy: the check then passes. |
| Tests on that scratch copy | `tests/identity`: 410 passed and 7 failed, all in tests that describe the repository file. The other tests: 1174 passed. | `T1.1` names the tests to change. |
| `tests/identity/test_service_integration.py::TestConfirmAndChangeRequest::test_confirm_proposed_set_transitions_lifecycle` | Uses the repository policy and relies on `taxa` allocation being off. It needs a database, so it was skipped in the trial. | Give the test its own policy (`T1.1`). Otherwise it fails, because the test database has no `taxa` allocator. |
| `src/api/identity_router.py::get_identity_policy`, `get_identity_service` | The policy file is read again for each request. | A new policy file works without a restart. |
| `deployment/container/Containerfile`, `podman-compose.yml` | `config/` is not in the image. It is mounted from the deployment account. | A release does not turn on allocation. Copying the file does (`T4.2`). |
| `deployment/scripts/sync-to-deploy --sync-config` | Replaces all four files: `config.yml`, `entities.yml`, `prompts.yml` and `identity_policy.yml`. | Use it only if the other three already match. Otherwise copy the one file. From the merge of `T1.1` until `T4.2`, do not use `--sync-config`. |

### Running services

| Source | Finding | Planning implication |
|---|---|---|
| `GET /identity/capabilities` on the Authority Service | 12 entries, and 66 differences with `--cutover-operations`: `taxa_tree_master` is unknown, 62 types have no entry, and `method`, `data_type` and `unit` do not allocate. `site`, `feature_type`, `sample_group`, `sample`, `dataset` and `submission` already allocate. | The baseline for `V-5`. Six types can allocate as soon as the backfill has added their allocators, before this phase. |
| `GET /openapi.json` on the Authority Service | `approved_aggregate_id` must be above 0, so the phase 3 software is not running. The response has no release number. | `V-3` used this limit to recognize the phase 3 software. Since 2026-12-29 it checks the image tag instead, because the next release refuses this request. |
| `https://authority-service.sead.se` from the host | The server presents a certificate for `browser.sead.se`, so the policy check with that address fails. `http://localhost:8024` works. | Run `V-5` on the host with the local port. Do not turn off certificate checks. The certificate is outside this phase; see Risks. |
| `GET /api/v1/health` on the two local Shape Shifter ports | 8012 runs 2.3.0 and 8013 runs 2.13.0. Neither has the phase 3 software. | No other phase plan updates the running services, and phase 6 leaves it to phase 7. Area 2 does it. |
| `shared/target-models/` in the data folder of `shape-shifter.sead.se` | Standard model 2.11.0 and taxa model 1.0.0, without `public_uuid`. Both equal a committed version, so nobody has edited them there. All 15 projects that load a shared model use these files. | Replace them after the software is updated: older software refuses `public_uuid`. |
| `data_provider_code` in the deployed projects | 16 projects have a saved pair. | Once allocation is on, only the registration token stops them from making a delivery before their checklist is done. See Risks. |

### Test change request

| Source | Finding | Planning implication |
|---|---|---|
| [Project checklist](PROJECT_PROVIDER_SCOPE_CUTOVER.md#for-each-project) | Steps 6 and 7, a project delivery and its deployment, need gate 7 to have passed. | The test change request cannot be a project delivery. It is hand-written, and its author calls `POST /identity/resolve` (`D8`). |
| `sead_change_control` [#461](https://github.com/humlab-sead/sead_change_control/issues/461), `general:20261219_DML_ADD_DATING_SAMPLE_TYPE` | Adds one `tbl_sample_types` row, "Dating sample". Philip Buckland approved the row in the issue, where it is spelled "Dating Sample". The owner chose the lowercase form on 2026-12-19, to match the other names. The Strucke data needs it. | Chosen by the owner on 2026-12-19 as the test change request: one tracked row, and no change to existing rows. |
| `sead_staging` | 18 sample types, highest ID 22, none named "Dating sample". `type_name` is unique. The table has no triggers. | SIMS should issue `sample_type` ID 23 or higher. The gaps at 15 and 17 to 19 are not filled. |
| First version of the SQL | Calculated the ID from the highest one, set no UUID, and inserted the name "Dating pseudosample", which exists as ID 14. | Rewritten on 2026-12-19 (`T3.2`). |
| `Strucke_zenodo_v3_MS` in the deployed projects | Has the sample type with the same name and another description. | After gate 7, the project must map its row to the new ID. |
| Pull request [#429](https://github.com/humlab-sead/sead_change_control/pull/429), the pH unit | Needs a SIMS ID and UUID too. Phase 4 puts it on hold. | Not part of this phase. It can follow the steps of `T5.1` and `T5.2` after gate 7. |
| `sead://admin` scope in SIMS | Described as "adding or modifying classifiers, methods, and other SEAD-administered entities". Scopes that do not start with `provider://` need no registered keys. | Use it for the request. The body in `T5.1` was validated against `ResolveRequest`. |
| `sample_type` in the policy | `auto_confirm: false`. | The Binding Set stays `proposed` until it is confirmed. `POST …/change-request` works only after that. |
| `bin/deploy-staging::deploy_single_cr` | Runs `sqitch deploy --mode change --no-verify --to <change>`. | It also deploys earlier pending changes in `general`, so check that there are none (`V-9`). Run the verify script by hand. |
| `has_table_privilege` on `sead_staging` | `sead_authority` cannot read `tbl_property_types`, `tbl_property_type_groups`, `tbl_site_types` and `tbl_site_type_groups`. `sead_ro` can read all 71 tables. | Run the coverage check with `sead_ro` for SEAD, not with the role of the service. |
| Phase 3, Authority Service, `T5.2` results | `scripts/verify_sims_identity_candidates.sh setup` fails on a new dump of `sead_staging`. | Rehearse on a build from empty that includes `CR_s`, as in phases 5 and 6. |

## Scope

**In scope:**

- the operations of `D15` in the repository policy file and on the host
- the phase 3 software and target model files on the running services
- caller tokens for the running services, and a temporary caller for the test change request
- one hand-written change request with live SIMS allocation, rehearsed and then deployed on staging
- the result of gate 7

**Out of scope:**

- project deliveries, registration of project keys, and `SHAPE_SHIFTER_INGEST_STAGING_TARGET_SCHEMA` (phase 8)
- [new classifier rows](../../future/ALLOW_NEW_CLASSIFIER_ROWS.md) from Shape Shifter projects
- tools for manual allocation ([sead_change_control#509](https://github.com/humlab-sead/sead_change_control/issues/509))
- installing `test-authority-service.sead.se` ([sead_authority_service#147](https://github.com/humlab-sead/sead_authority_service/issues/147))
- the pH unit in `sead_change_control` #429
- production

**Affected:** in `sead_authority_service`, `config/identity_policy.yml`, three test files and `docs/SIMS/OPERATIONS.md`; in `sead_change_control`, one change in `general`; the running Authority Service and Shape Shifter; the identity database; `sead_staging`; the cutover documents.

**Must keep working:** child types have no operations; `sample_group`, `sample`, `dataset` and `submission` cannot be bound to existing rows; a type without an entry is refused with HTTP 422; a Binding Set with a shared type waits for confirmation; reconciliation and record selection on the running service.

## Work Breakdown

### Area 1: Set the decided operations in the repository policy

**Objective:** The released policy file has the operations of `D15`.

**Affected code:** `config/identity_policy.yml`, `tests/identity/`, `docs/SIMS/OPERATIONS.md`, all in `sead_authority_service`.

**Dependencies:** the phase 3 release, so that release still has the new operations off.

**Tasks:**

* [x] `T1.1` **Change:** Turn on the operations.
  * **Target:** `config/identity_policy.yml`; `test_capabilities.py`, `test_policy.py`, `test_policy_check.py` and `test_service_integration.py` in `tests/identity/`.
  * **Current → required:** 65 types differ from `D15` → `bind_existing` and `allocate_new` are `true` for every type under `entities` in `src/identity_backfill/entity_set.yml`, except `sample_group`, `sample`, `dataset` and `submission`, which stay as they are.
  * **Implementation:**
    1. Change only `operations` values. Leave `abundance`, `sample_dimension` and the `defaults` block off.
    2. Correct the header: the file is read for each request, not once at startup. Replace the note that only site binding and site and sample allocation are verified with a reference to `D15`.
    3. Change the tests:

       | Test | Change |
       |---|---|
       | `test_real_policy_exposes_expected_capabilities`, `test_taxa_in_real_policy` | `taxa` allocates |
       | `test_resolve_refuses_a_listed_type_with_operations_off` | use `abundance` and `sample_dimension` in place of `location` and `submission_task` |
       | `test_repository_file_is_not_ready_for_cutover_operations` | the repository file passes with exit status 0; rename the test |
       | `test_confirm_proposed_set_transitions_lifecycle`, and in `TestRejectBindingSet` `test_new_run_succeeds_after_reject`, `test_replay_after_confirm_returns_confirmed` and `test_confirm_rejected_set_conflicts` | pass an `IdentityPolicy` made from a temporary file in which `taxa` does not allocate |

    4. Add a test that binding an existing `sample` is refused with HTTP 422.
  * **Constraints:** The diff of the policy file has 126 changed values and the comments, and nothing else.
  * **Progress 2026-12-21:** 9 of the 126 values are changed, merged into `dev` in [sead_authority_service#169](https://github.com/humlab-sead/sead_authority_service/pull/169) and released in [v2.3.0](https://github.com/humlab-sead/sead_authority_service/releases/tag/v2.3.0): both operations are on for `taxa` and the four `taxa_tree_*` types (E3 of the [`arbodat-taxa` review](../../ENABLE_ARBODAT_PROJECTS/ARBODAT_TAXA_REVIEW.md)). 117 values for 60 types remain. The v2.3.0 file is also on the host since 2026-12-21, before gate 6, and stays there (decided by Roger Mähler). In the test table, the first and last rows are done. The last row had listed only the first of its four tests; the other three also failed when `taxa` allocated.
  * **Progress 2026-12-28:** The other 117 values and the comments are changed on branch `feat/enable-cutover-operations` of `sead_authority_service`, not yet committed. The tests in the table are changed and the `sample` test is added. `V-1` passes: `No findings`; 419 identity tests passed and 107 were skipped, 1288 other tests passed and 19 were skipped. `V-2` passes: Ruff and `make lint` are clean, and the `confirm_proposed` database test passed on the helper database. The other database tests there do not all pass on unchanged `dev`: `test_reject_invalidates_minted_identities_only` fails, and tests in `TestResolveAndBindSite` fail and one hangs. The database tests resolve only `site`, `sample`, `sample_group` and `taxa`, whose operations these 117 values do not change.
  * **Progress 2026-12-29:** The branch was updated from `dev`, and the changes are merged into `dev` in [sead_authority_service#184](https://github.com/humlab-sead/sead_authority_service/pull/184). Before the merge, `V-1` passed on the updated branch: `No findings`; 419 identity tests passed and 107 were skipped, 1386 other tests passed and 19 were skipped. `V-2` passed: Ruff and `make lint` are clean, and the `confirm_proposed` database test passed on the helper database. The other database tests were not run again.
  * **Validation:** `V-1`, `V-2`.
* [x] `T1.2` **Change:** Document and release.
  * **Target:** `docs/SIMS/OPERATIONS.md`, "Operations in the repository file"; an Authority Service release.
  * **Implementation:** Update the table and its date. Merge into `dev` through a pull request with commit type `feat`, then promote to `staging` and `main` when the owner asks. State in the pull request that a release does not change the policy on a host, and that `--sync-config` must not be used before gate 6 has passed.
  * **Progress 2026-12-28:** The table and its date are updated on the same branch. The pull request, promotion and release remain.
  * **Progress 2026-12-29:** Merged into `dev` with `T1.1` in [sead_authority_service#184](https://github.com/humlab-sead/sead_authority_service/pull/184), which has the two statements about the host policy and `--sync-config`. Promotion to `staging` and `main` and the release remain. The release will also contain the caller tokens of [sead_authority_service#182](https://github.com/humlab-sead/sead_authority_service/pull/182); see [Risks And Open Questions](#risks-and-open-questions).
  * **Progress 2026-12-29, promotion:** Promoted to `staging` in [sead_authority_service#186](https://github.com/humlab-sead/sead_authority_service/pull/186), which published the `staging` image. Promotion to `main` waits for the staging validation that `T2.1` names.
  * **Progress 2026-12-29, staging validation:** Passed with the `staging` image of that promotion (`9e63908`) and Shape Shifter 2.19.0. It is `T4.2` in the security plan, with that plan's own `V-7` and `V-8`. The promotion to `main` no longer waits for it; it is made when the owner asks. The release follows from it.
  * **Result 2026-12-29:** Done. Promoted to `main` in [sead_authority_service#188](https://github.com/humlab-sead/sead_authority_service/pull/188) and released as [v2.5.0](https://github.com/humlab-sead/sead_authority_service/releases/tag/v2.5.0). The image is published. The code, configuration, schema and deployment files are the same as in `9e63908`, which passed the staging validation. The release does not change the running service or its policy.
  * **Validation:** `V-1`, `V-2`.

**Completion evidence:** `V-1` and `V-2` pass, and the release exists.

### Area 2: Update the running services

**Objective:** The Authority Service and Shape Shifter run the phase 3 software, and Shape Shifter uses target models with `public_uuid`.

**Affected systems:** the deployment accounts `authority-service.sead.se` and `shape-shifter.sead.se`; `test-shape-shifter.sead.se` is only checked.

**Dependencies:** gate 3; `T1.2`. If a service has already been updated, only check it. Do `T2.2` before `T2.1`: the new Authority Service refuses requests without a token, and the current one ignores tokens.

**Tasks:**

* [x] `T2.1` **Change:** Update the Authority Service to the release from `T1.2`.
  * **Implementation:**
    1. Note the current `SEAD_AUTHORITY_IMAGE_TAG` in `~/container/.env`, for the record.
    2. From a checkout of the release, run `deployment/scripts/sync-to-deploy authority-service.sead.se --dry-run`. Record which of the four configuration files differ. If `entities.yml` differs, compare it with the release first: an image that does not match its classifier configuration does not start.
    3. Run the same command without `--dry-run` and without `--sync-config`.
    4. As the deployment account, copy `~/container/config/config.yml` to `config.yml.before-tokens` in the same folder. Then copy the `api_access` block from `config/config.yml` of the release into the host's `config.yml`, and change nothing else in it.
    5. In `~/container/.env`, set `API_TOKEN_SHA256_SHAPE_SHIFTER` to the hash from `T2.2`, and `API_TOKEN_SHA256_SIMS_OPERATOR_1` to the hash of the token of the person who runs `V-5`. "Caller Access" in `docs/OPERATIONS.md` in `sead_authority_service` describes how a token is issued. Only hashes go in this file.
    6. Set the new tag and, as the deployment account in `~/container`, run `make pull`, `make restart` and `make healthcheck`. The startup log must have no warning about an API caller.
    7. Run the "Shape Shifter test" in the same guide. It sends Shape Shifter's own token.
  * **Constraints:** The policy on the host stays unchanged here, so do not use `--sync-config`. Do not start before Shape Shifter sends its token (`T2.2`), and before the staging validation in the [security plan](https://github.com/humlab-sead/sead_authority_service/blob/dev/docs/proposals/SECURITY_HARDENING/SECURITY_HARDENING_PHASE_3_TASK_PLAN.md) has passed. Do not go back to a release without caller tokens: if the new one fails, run `make down` and deploy a fix. See "Rollback" in the guide.
  * **Validation:** `V-3`.
  * **Progress 2026-12-28:** The running service has `minimum` `0`, so it runs the phase 3 software. The release from `T1.2` does not exist yet. The image tag and the configuration files on the host were not read.
  * **Progress 2026-12-29:** The staging validation in the security plan has passed, so this task waited only for the release from `T1.2`. That release is v2.5.0, so the task can start: the tag for step 6 is `v2.5.0`, and the checkout for step 2 is the tag of the same name.
  * **Changed 2026-12-29:** Steps 4, 5 and 7 and the last two constraints were added, because the release will contain the caller tokens of [sead_authority_service#182](https://github.com/humlab-sead/sead_authority_service/pull/182).
  * **Done 2026-12-29:** Roger Mähler deployed v2.5.0. Checked afterwards with reads only: the container runs the image of the release commit; `/is_alive` answers 200 without a token, and `/docs`, `/openapi.json`, `/reconcile`, `/identity/capabilities` and `/identity/scopes` answer 401; the startup log has no warnings; and the "Shape Shifter test" passes with Shape Shifter's own token. With the results of `T2.2` and `T2.3`, `V-3` passes.
  * **Deviations 2026-12-29:** All four configuration files on the host now equal the release, including `identity_policy.yml`, which this task should have left unchanged; see `T4.2`. No copy of the earlier `config.yml` or `identity_policy.yml` was found in `~/container`. The hash of an operator token (step 5) was set later the same day, followed by a second restart. The service accepts the token.
* [x] `T2.2` **Change:** Update Shape Shifter, and then its target models and its token.
  * **Implementation:**
    1. Confirm in `~/config/deployment.env` which local port belongs to `shape-shifter.sead.se`, and note the current ref.
    2. Deploy the phase 3 release with `sudo deployment/container-host/deploy/deploy_environment.sh shape-shifter.sead.se --host-port <port> --ref <release>`, after refreshing `~/container` with `sync-to-deploy`. See the [deployment guide](../../../../deployment/container/DEPLOYMENT.md).
    3. Copy the two files in `resources/target_models/` of the same release over those in `~/container-data/shared/target-models/`. Keep the owner and mode. Then run `make restart`.
    4. Deploy a release that contains [sead_shape_shifter#1081](https://github.com/humlab-sead/sead_shape_shifter/pull/1081) by repeating steps 1 to 3 with it. Version 2.18.0 does not contain it.
    5. Set the service token as [Set Up the SIMS Integration](../../../OPERATIONS.md#set-up-the-sims-integration) describes, and run `make restart`. Do not set the registration secret, which that section also describes; see Risks. Give only the printed hash to the person who does `T2.1`.
  * **Constraints:** Follow this order. The old software refuses the new files, and the new software refuses to add tracked rows with the old files. Copy the files again if the two differ from the committed versions named in Repository Findings: someone may have edited them.
  * **Validation:** `V-3`.
  * **Progress 2026-12-28:** Already updated, so only checked. Port 8013 runs 2.18.0, and the standard model 2.12.2 and the taxa model 1.2.0 in the data folder equal the files of v2.18.0. The port was told apart by its version; `~/config/deployment.env` was not read.
  * **Reopened 2026-12-29:** Steps 4 and 5 were added, because Shape Shifter 2.18.0 sends no token.
  * **Done 2026-12-29:** Roger Mähler deployed [v2.19.0](https://github.com/humlab-sead/sead_shape_shifter/releases/tag/v2.19.0) with its target models and set the service token. Checked afterwards: port 8013 runs 2.19.0, and the standard model 2.14.0 and the taxa model 1.2.0 in the data folder equal the files of v2.19.0. The token was not checked, because the running Authority Service ignores it. The "Shape Shifter test" in `T2.1` checks it.
* [x] `T2.3` **Change:** Make sure that no test instance uses the real SIMS.
  * **Implementation:** Read `SHAPE_SHIFTER_SIMS_SERVICE_URL` of `test-shape-shifter.sead.se`, which runs 2.3.0. If it points to the running Authority Service, the owner removes it or updates the instance in the same way as `T2.2`.
  * **Validation:** `V-3`.
  * **Progress 2026-12-28:** Port 8012 still runs 2.3.0. The setting was not read, because the deployment account's files are not open to other accounts. Without the setting, 2.3.0 uses `http://localhost:8000`.
  * **Result 2026-12-29:** Done. The instance now runs 2.19.0. Its setting was read: it does not point to the running Authority Service, and nothing answers at the address. It has no service token and no registration secret. During the staging validation it used the disposable staging instance, and afterwards it got its earlier address back.

**Completion evidence:** `V-3` passes.

### Area 3: Write and rehearse the test change request

**Objective:** The change request and every command of Areas 4 and 5 have worked on copies.

**Affected code:** in `sead_change_control`: `general/deploy/20261219_DML_ADD_DATING_SAMPLE_TYPE.sql`, the files of the same name in `general/verify/` and `general/revert/`, and `general/sqitch.plan`. All four are on the branch of #523 and not on `dev`.

**Dependencies:** `T1.1`. `T3.3` also needs the release of `CR_s` from phase 5 and gate 6.

**Tasks:**

* [x] `T3.1` **Change:** Keep the change request on its own branch until it has its values.
  * **Implementation:**
    1. Done on 2026-12-19: the four files are on branch `feat/add-dating-sample-type`, in draft pull request [#523](https://github.com/humlab-sead/sead_change_control/pull/523).
    2. Tell the owner of gate 4 about it. The search of phase 4 (`V-4` there) lists the branch, because it inserts a tracked row. It is held in the same way as #429.
    3. Add a reviewer to the `Reviewer` line of the SQL header.
  * **Constraints:** Do not merge it into `dev` before `T5.2`. Without its values the deploy script stops, and so does every build that includes it, such as the build of S in phase 5.
  * **Validation:** `V-9`.
  * **Progress 2026-12-28:** Steps 1 and 2 are done: the [freeze start record](freeze/FREEZE_START_STATE.md) lists #523 as a held draft. A reviewer (step 3) is still missing.
  * **Done 2026-12-29:** Roger Mähler is the reviewer.
* [x] `T3.2` **Change:** Rewrite the SQL so that it uses only values from SIMS. Done on 2026-12-19.
  * **Target:** the deploy, verify and revert files.
  * **Current → required:** a calculated ID and no UUID → both values are constants that are `null` until SIMS has issued them.
  * **Result:**
    - Deploy stops with an error while a value is `null`. Otherwise it is one plain insert, so an ID, UUID or name that is in use stops it too.
    - Verify fails unless the row has this ID, UUID and name.
    - Revert does nothing, because change control is forward-only.
  * **Constraints:** Keep the change name. Its line must come last in `general/sqitch.plan`, after the tag that phase 5 adds, and require `sead_model:<CR_s>`, because it inserts a tracked row.
  * **Validation:** Tested on 2026-12-19 in an in-process PostgreSQL 19 (PGlite) with a copy of the table definition, with and without the UUID default. Seven cases had the expected result: values missing, ID in use, verify before deployment, deploy, verify, verify with another UUID, and deploy again. `V-4` repeats it on a full copy.
  * **Open constraint, 2026-12-28:** The plan line on the branch of #523 was written before `CR_s` existed. It requires nothing, and its planner is not the identity to use for new plan lines. Before `T3.3`, merge `dev` into the branch and give the line `[sead_model:20261226_DML_SET_TRACKED_IDENTITIES]` and planner `Roger Mähler <roger.mahler@umu.se>`. Tried without committing: the merge is clean, the change stays last in `general/sqitch.plan`, and Sqitch 1.6.1 parses the corrected line.
  * **Closed 2026-12-29:** `dev` is merged into the branch, and the line has the requirement and the planner.
* [x] `T3.3` **Change:** Rehearse on disposable copies, with the owner's approval of the container and of the copy of the identity database.
  * **Target:** container `sead-cutover-phase7` on `127.0.0.1:55457`. Choose another port if it is taken.
  * **Implementation:**
    1. From the `sead_change_control` root, start the server and build a database from empty that includes `CR_s`. `$TAG` is the Sqitch tag of `CR_s`. The only expected error from the roles file is that role `postgres` exists.

       ```bash
       podman run --rm -d --name sead-cutover-phase7 -e POSTGRES_HOST_AUTH_METHOD=trust \
         -p 127.0.0.1:55457:5432 docker.io/postgis/postgis:18-3.6
       until pg_isready -q -h 127.0.0.1 -p 55457; do sleep 1; done
       mkdir -p tmp
       pg_dumpall -h <staging host> -p <staging port> -U <read-only role> -w --roles-only --no-role-passwords > tmp/phase7_roles.sql
       psql -X -h 127.0.0.1 -p 55457 -U postgres -f tmp/phase7_roles.sql
       psql -X -h 127.0.0.1 -p 55457 -U humlab_admin -d postgres -c "create database sead_staging"
       ./bin/deploy-staging --host 127.0.0.1 --port 55457 --user humlab_admin --create-database --source-type empty \
         --target-db-name sead_staging_phase7 --deploy-to-tag "$TAG"
       ```

    2. From the `sead_authority_service` root, copy the identity database as it is after gate 6:

       ```bash
       copy="$HOME/.cache/sead-authority-service/identity_phase7.dump"
       scripts/backup_identity_schema.sh --host <host> --port <port> --user <user> --database <identity database> --output "$copy"
       createdb -h 127.0.0.1 -p 55457 -U postgres sead_identity_phase7
       scripts/restore_identity_schema.sh --file "$copy" --host 127.0.0.1 --port 55457 --user postgres --database sead_identity_phase7
       ```

    3. Copy the configuration, and add the caller `gate-7` from `T5.1` to `tmp/phase7-config/config.yml`. Set the variables under [Connections](#connections) to the two copies, make two tokens for the rehearsal only, and start the service with the repository policy:

       ```bash
       cp -r config tmp/phase7-config      # then add the caller
       export CONFIG_FILE=tmp/phase7-config/config.yml
       (umask 077; openssl rand -hex 32 > tmp/phase7-operator-token; openssl rand -hex 32 > tmp/phase7-gate-token)
       export API_TOKEN_SHA256_SIMS_OPERATOR_1=$(printf %s "$(cat tmp/phase7-operator-token)" | sha256sum | cut -d' ' -f1)
       export API_TOKEN_SHA256_GATE_7=$(printf %s "$(cat tmp/phase7-gate-token)" | sha256sum | cut -d' ' -f1)
       uv run uvicorn main:app --host 127.0.0.1 --port 8099
       ```

    4. With `SIMS=http://127.0.0.1:8099`, run `V-5` with `--url "$SIMS"` and `--token-file tmp/phase7-operator-token`. Then, with `token_file=tmp/phase7-gate-token`, send the request, confirmation and association from `T5.1`. Repeat the request once, and check that SIMS returns the same ID and UUID.
    5. Run `V-6`. It exits with 0 and prints `info sims_only: sample_type`, because the ID is not deployed yet.
    6. Put the rehearsal values in the deploy and verify files, in place of `null`, without committing them, and deploy with the command that `bin/deploy-staging` uses:

       ```bash
       sqitch deploy --target db:pg://humlab_admin@127.0.0.1:55457/sead_staging_phase7 \
         --mode change --no-verify -C general --to 20261219_DML_ADD_DATING_SAMPLE_TYPE
       ```

    7. Run `V-7`, `V-8` and `V-6`. The `sims_only` line for `sample_type` is gone.
    8. Run the deploy file again with `psql`. It fails on the existing row, and `V-8` still passes.
    9. Set the values in the SQL files back to `null`. Stop the service and the container, and delete the roles file, the copy of the identity database, `tmp/phase7-config` and the two token files.
  * **Constraints:** Check the two targets that `V-6` prints before going on. Do not touch other containers on the machine.
  * **Validation:** `V-4`.
  * **Result 2026-12-29:** Done, with the approval of Roger Mähler. The SEAD database was built from empty to `@2027.01`, and the identity database was copied the same day. `V-5` had no findings. SIMS issued `sample_type` ID 23 with a UUID in a `proposed` Binding Set, which was confirmed and linked to the change. The repeated request gave the same ID and UUID. Before the deployment, `V-6` exited with 0 and printed `info sims_only: sample_type`. The SQL stopped while its values were `null`. With the values, it deployed, and `V-7`, `V-8` and `V-6` passed, without the `sims_only` line. A second run failed on the existing row, and `V-8` still passed. The container, the copies and the tokens are deleted.
  * **Deviation 2026-12-29:** The build ran in a temporary clone of `origin/dev`, because `bin/deploy-staging` runs `git pull` and stops when a merge is not committed. The rehearsal values were written only in that clone, never on the branch of #523.

**Completion evidence:** `V-4` passes, and no rehearsal value is left in a file.

### Area 4: Turn on allocation

**Objective:** The running service allows exactly the operations of `D15`.

**Affected systems:** `~/container/config/identity_policy.yml` of `authority-service.sead.se`.

**Dependencies:** gate 6; Areas 1 to 3.

**Tasks:**

* [x] `T4.1` **Change:** Record the state before the change.
  * **Implementation:**
    1. Run `V-6`. It must be clean, as it was when gate 6 passed.
    2. Back up the identity database with `make backup` in `~/container`.
    3. Run `V-5` and record the differences.
  * **Validation:** `V-5`, `V-6`.
  * **Changed 2026-12-29:** `T4.2` was carried out first. This task can still serve its purpose, because the service had received no identity writes between its restart with the new policy and the check that day. Do it before the first allocation. Step 3 can no longer record the differences before the change, because the new policy is already in place. The daily backup of 2026-12-29, 02:30, was made before the change.
  * **Done 2026-12-29:** `V-5` and `V-6` ran on the real systems with no findings, exit code 0. `make backup` made a backup at 22:15. If `T5.1` is not done the same day, repeat this task first.
* [x] `T4.2` **Change:** Replace the policy file on the host.
  * **Implementation:**
    1. From the checkout used in `T2.1`, run `deployment/scripts/sync-to-deploy authority-service.sead.se --dry-run`.
    2. As the deployment account, copy the current file to `~/container/config/identity_policy.yml.before-gate-7`.
    3. If only `identity_policy.yml` differs, run the command with `--sync-config`. If another file differs too, replace this one file only:

       ```bash
       sudo -n -u authority-service.sead.se tee ~authority-service.sead.se/container/config/identity_policy.yml \
         < config/identity_policy.yml > /dev/null
       ```

    4. If `~/container/config/OVERRIDES.md` mentions the policy file, remove that entry.
    5. Run `V-5`. No restart is needed.
  * **Constraints:** If `V-5` reports anything, put the old file back and stop.
  * **Validation:** `V-5`.
  * **Carried out early, 2026-12-29:** The file was replaced together with `T2.1`, before `T3.3` and `T4.1`. It equals the file of v2.5.0. The running service reports 71 types with `allocate_new` and 67 with `bind_existing`; the policy of v2.4.0 has 11 and 10. There is no `identity_policy.yml.before-gate-7`. If the change must be undone, use the file of v2.4.0, which may differ from the one that was on the host.
  * **Decision 2026-12-29:** Roger Mähler keeps the new policy. Nobody else dispatches change requests, and none are planned in the near future, so an unplanned allocation is unlikely. `T3.3` and `T4.1` are still required before the first allocation.
  * **Done 2026-12-29:** `V-5` ran at 18:51 against the running v2.5.0 service, with the operator token: "No findings", exit code 0. It must be run again before the deployment (`T5.3`).

**Completion evidence:** `V-5` exits with 0 on the running service (`VM-16`). Record the date and time.

### Area 5: Deploy the test change request and pass the gate

**Objective:** A row with an ID and UUID from the real SIMS is on staging, and SEAD and SIMS agree.

**Affected systems:** the identity database, `sead_staging`, `sead_change_control`, and the cutover documents.

**Dependencies:** Area 4.

**Tasks:**

* [x] `T5.1` **Change:** Allocate the ID and UUID.
  * **Implementation:** First add a temporary caller, so that the log shows who made these requests and Shape Shifter's token is not used for them. The person who sends the requests makes the token on the host, and gives only the printed hash to the service operator:

    ```bash
    token_file="$HOME/.config/sead/gate-7-token"
    (umask 077; mkdir -p ~/.config/sead; openssl rand -hex 32 > "$token_file")
    printf %s "$(cat "$token_file")" | sha256sum
    ```

    As the deployment account, set `API_TOKEN_SHA256_GATE_7` in `~/container/.env` to the hash. Add this entry at the end of `api_access.callers` in `~/container/config/config.yml`, and run `make restart`. Do not commit the entry:

    ```yaml
        - name: "gate-7"
          grants:
            - "sims.resolve"
            - "sims.binding_sets.confirm"
            - "sims.binding_sets.reject"
            - "sims.binding_sets.associate"
          token_sha256:
            - "${API_TOKEN_SHA256_GATE_7}"
    ```

    Then send the request on the host, with `SIMS=http://localhost:8024`:

    ```bash
    out="$HOME/.cache/sead-authority-service/dating_sample_type.json"
    auth() { printf 'Authorization: Bearer %s' "$(cat "$token_file")"; }
    curl -fsS -X POST "$SIMS/identity/resolve" -H @<(auth) -H 'Content-Type: application/json' -o "$out" -d '{
      "scope_name": "sead://admin", "run_id": "20261219_DML_ADD_DATING_SAMPLE_TYPE",
      "submission_name": "20261219_DML_ADD_DATING_SAMPLE_TYPE", "created_by": "gate-7",
      "requests": [{"entity_type": "sample_type",
        "primary_signal": {"identity_type": "business_key", "identity_value": "type_name=Dating sample"}}]}'
    jq -r '.outcomes[0] | [.outcome, .target_id, .tracked_identity_uuid] | @tsv' "$out"
    jq -r '.binding_set | [.binding_set_uuid, .lifecycle_state] | @tsv' "$out"
    ```

    Expect `new`, an ID above the highest `sample_type_id` on staging, a UUID, and the state `proposed`. Then confirm the Binding Set and link it to the change:

    ```bash
    set_uuid=$(jq -r .binding_set.binding_set_uuid "$out")
    curl -fsS -X POST "$SIMS/identity/binding-sets/$set_uuid/confirm" -H @<(auth)
    curl -fsS -X POST "$SIMS/identity/binding-sets/$set_uuid/change-request" -H @<(auth) -H 'Content-Type: application/json' \
      -d '{"change_request_name": "general:20261219_DML_ADD_DATING_SAMPLE_TYPE"}'
    ```

    Last, remove the temporary caller: delete the entry from `config.yml` and the variable from `.env`, and run `make restart`. Check that the token no longer works, and delete it:

    ```bash
    curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$SIMS/identity/resolve" -H @<(auth)      # 401
    rm "$token_file"
    ```

  * **Constraints:** Repeating the same request is safe: SIMS returns the first answer. Never change `run_id` to get another ID. If the result is not as expected, do not confirm. Reject the set with `POST …/reject` and report it. Remove the temporary caller in that case too.
  * **Validation:** `V-7`.
  * **Result 2026-12-29:** Done, with the approval of Roger Mähler. SIMS issued `sample_type` ID 23 with UUID `96995b9c-51d3-4ce4-9b8c-d7d39d239175`. Binding Set `e6cff2dd-16fd-44ec-8086-2419a6517ef0` was `proposed`, and is now confirmed and linked to `general:20261219_DML_ADD_DATING_SAMPLE_TYPE`. The operator script reads it. Afterwards the temporary caller was removed, its token got 401 and was deleted, and it is not in the logs.
* [x] `T5.2` **Change:** Put the values in the change request, and merge it.
  * **Target:** the deploy and verify files from `T3.2`.
  * **Implementation:** In both files, replace the two `null` values with the ID and the quoted UUID from the response. Update the branch from `dev`, and check that the change is still the last line of `general/sqitch.plan`. Run `V-7`, then merge the pull request from `T3.1` into `dev`. Use `Refs #461`, and name the Binding Set in the pull request. Close the issue when gate 7 has passed.
  * **Constraints:** The change has no Sqitch tag yet. It gets one with the next release of `sead_change_control`.
  * **Done 2026-12-29:** `V-7` passes for both files, and [#523](https://github.com/humlab-sead/sead_change_control/pull/523) is merged into `dev`. #461 stays open until gate 7 has passed.
  * **Validation:** `V-7`, `V-9`.
* [x] `T5.3` **Change:** Deploy it on staging (`VM-12`).
  * **Implementation:**
    1. Run `V-5` again, so that the check comes before the deployment (`PH7-AC-3`). Run `V-9`.
    2. Save the table counts with the command of `V-2` in the [phase 4 plan](SEAD_IDENTITY_CUTOVER_PHASE_4_TASK_PLAN.md#validation-and-testing), to `/tmp/before.csv`.
    3. From `sead_change_control` on `dev`, run the command with `--dry-run` first, then without it:

       ```bash
       ./bin/deploy-staging --host <host> --port <port> --user <user> --target-db-name sead_staging \
         --deploy-single-change-request 20261219_DML_ADD_DATING_SAMPLE_TYPE
       ```

    4. Save the counts to `/tmp/after.csv`, and run `V-8` and `V-6`.
  * **Constraints:** A failed deployment writes nothing. Correct the SQL and deploy again with the same ID and UUID. If the change is given up after the Binding Set is confirmed, leave the identity: an unused ID is only a gap.
  * **Validation:** `V-5`, `V-6`, `V-8`, `V-9`.
  * **Result 2026-12-29:** Done at 23:08, with the approval of Roger Mähler. Just before it, `V-5` had no findings and `V-9` listed only this change. The verify script succeeds, and the row equals the SIMS response. Of the 71 tracked tables, only `tbl_sample_types` changed: from 18 to 19 rows, with 23 as the highest ID. `V-6` has no findings and no `sims_only` line, and `V-9` lists nothing.
  * **Deviation 2026-12-29:** The deployment ran from the branch of #523, whose files were the same as `dev` after the merge. The table counts were saved in another temporary folder than `/tmp`.
* [x] `T5.4` **Change:** Record the result.
  * **Target and content:**
    - this plan: results with date, release versions, ID, UUID and Binding Set, the criteria, and the Progress Tracker
    - [cutover proposal](SEAD_IDENTITY_CUTOVER.md): the gate 7 `Result` cell, "Passed YYYY-MM-DD, <owner>", and the note under `D15` that the host file was not read
    - [phase plan](SEAD_IDENTITY_CUTOVER_PHASE_PLAN.md): Current Position, with the running versions and the enabled operations
    - [identity lifecycle](IDENTITY_LIFECYCLE_AFTER_CUTOVER.md): Status
    - `sead_change_control` #461: the new `sample_type_id`, for the Strucke project. Then close it
  * **Constraints:** The owner of gate 7, Roger Mähler, decides that the gate has passed. Ask before committing or opening a pull request.
  * **Validation:** `V-10`.
  * **Result 2026-12-29:** Roger Mähler decided that gate 7 has passed. The proposal, summary, phase plan, lifecycle proposal and index are updated, and #461 has the new ID and is closed. The policy file on the host equals the file of v2.5.0. Nothing of the caller `gate-7` is left on the host, and no value from the rehearsal is in a repository or on staging.

**Completion evidence:** `V-5` to `V-9` pass on the real systems, and the gate 7 result is recorded.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected result |
|---|---|---|---|
| `PH7-AC-1` | `T2.1`, `T2.2`, `T2.3`, `T3.1`, `T3.2`, `T3.3`, `T4.1`, `T5.1`, `T5.2`, `T5.3`, `T5.4` | `V-3`, `V-4`, `V-6`, `V-8`, `V-9`, `V-10` | The change is in `sqitch.changes` on staging. The coverage check exits with 0 and has no `sims_only` line for `sample_type` |
| `PH7-AC-2` | `T3.2`, `T5.1`, `T5.2`, `T5.3` | `V-7`, `V-8` | The only new tracked row is the sample type, and its ID and UUID equal the SIMS response |
| `PH7-AC-3` | `T1.1`, `T1.2`, `T2.1`, `T4.1`, `T4.2`, `T5.3` | `V-1`, `V-2`, `V-5` | The check with `--cutover-operations` on the running service exits with 0, at a time before the deployment |

`V-5` covers `VM-16` of the phase plan. `V-6`, `V-7` and `V-8` cover `VM-12`.

## Validation And Testing

Run `V-1`, `V-2`, `V-5` and `V-6` from the `sead_authority_service` root, and `V-7` to `V-9` from the `sead_change_control` root. Baselines are from 2026-12-19.

| ID | Check and target | Command or method | Covers | Expected result | Baseline |
|---|---|---|---|---|---|
| `V-1` | Policy file and tests | `uv run python -m src.scripts.check_identity_policy --cutover-operations`; `uv run pytest -o addopts='' -q tests/identity`; `uv run pytest -o addopts='' -q tests --ignore=tests/identity --ignore=tests/integration` | `PH7-AC-3` | Exit status 0; tests pass, only database tests skipped | Check: 65 findings. Tests: 417 passed and 107 skipped; 1174 passed and 19 skipped |
| `V-2` | Code quality, and the changed database test | `uv run ruff check src tests`; `make lint`. On the helper database from `docs/DEVELOPMENT.md`, with its connection variables set: `SIMS_INTEGRATION_DB=1 uv run pytest -o addopts='' -q tests/identity/test_service_integration.py -k confirm_proposed` | `PH7-AC-3`, existing behavior | Pass, and the database test is not skipped | Not run: the change does not exist yet |
| `V-3` | Running versions | The commands below. For `T2.3`, read the setting | `PH7-AC-1` | The Authority Service runs the image of the release from `T1.2`, and answers 401 without a token; the Shape Shifter version is the release from step 4 of `T2.2`; the standard model is 2.12.0 or later, the taxa model 1.1.0 or later, and both equal the release; no test instance uses the real SIMS | Fail: `exclusiveMinimum` 0, 2.13.0, 2.11.0 and 1.0.0. The setting was not read |
| `V-4` | Rehearsal | The steps in `T3.3` | All criteria | As described in each step | Not run: needs a container and gate 6 |
| `V-5` | Policy of the running service (`VM-16`) | On the host: `uv run python -m src.scripts.check_identity_policy --url http://localhost:8024 --token-file ~/.config/sead/sims-operator-token --cutover-operations`, as a SIMS operator whose token hash is set on the service. Needs a checkout with [sead_authority_service#185](https://github.com/humlab-sead/sead_authority_service/pull/185) | `PH7-AC-3` | `No findings`, exit status 0 | Fail: 66 findings, exit status 1 |
| `V-6` | Coverage (`VM-12`) | With [Connections](#connections) set: `uv run python -m src.scripts.check_identity_coverage` | `PH7-AC-1` | Exit status 0. `sims_only` lines are allowed, but after the deployment none for `sample_type` | Not run on the real databases: they are not backfilled. Clean in the trial run that the phase 6 plan describes |
| `V-7` | The SQL has the values from SIMS | The command below | `PH7-AC-2` | `ok` for both files, and no `null` value left | Not run: future step |
| `V-8` | The deployed row (`VM-12`) | The commands below | `PH7-AC-1`, `PH7-AC-2` | The verify script succeeds. The row equals the response. The comparison shows only `tbl_sample_types`, with one more row and the new ID as the highest | Staging has 18 sample types, highest ID 22, and no "Dating sample". The verify script fails there, as it should |
| `V-9` | Nothing else is pending | `V-3` of the [phase 4 plan](SEAD_IDENTITY_CUTOVER_PHASE_4_TASK_PLAN.md#validation-and-testing), after `T5.2` is merged | `PH7-AC-1` | Before the deployment, only `general\|20261219_DML_ADD_DATING_SAMPLE_TYPE`, or also changes in other projects that the owner knows of. After it, that line is gone | Not run: future step |
| `V-10` | Changed documents | From the `sead_shape_shifter` root: `lychee --offline --no-progress --root-dir . docs/proposals/done/CUTOVER_AND_DEPLOYMENT/*.md`. Review that the record is complete and has no database address, port or user name | `PH7-AC-1` | 0 errors; the record is complete | Links pass, with this plan included |

**`V-3`,** on the host. Use the local port found in `T2.2`:

```bash
podman ps --format '{{.Image}}'      # as the deployment account of the Authority Service: the tag of the release
curl -sS -o /dev/null -w '%{http_code}\n' http://localhost:8024/identity/capabilities      # 401
curl -fsS http://localhost:<port>/api/v1/health | jq -r .version
for f in sead_standard_model sead_taxa_tree_model; do
  git show "<release>:resources/target_models/$f.yml" | cmp - "/data/shape-shifter.sead.se/container-data/shared/target-models/$f.yml" && echo "$f equal"
done
```

### Connections

For `V-6`, set both connections completely, so that no local `.env` file supplies a database. Passwords come from `~/.pgpass`.

```bash
export CONFIG_FILE=config/config.yml ENV_FILE=/dev/null
export SEAD_AUTHORITY_OPTIONS_DATABASE_{HOST=<host>,PORT=<port>,DBNAME=<SEAD database>,USER=sead_ro,PASSWORD=}
export SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_{HOST=<host>,PORT=<port>,DBNAME=<identity database>,USER=<user>,PASSWORD=}
```

The identity user needs `SELECT` on the identity tables. In the rehearsal, use `postgres` for both, and port 55457.

**`V-7`,** with `out` from `T5.1`:

```bash
id=$(jq -r '.outcomes[0].target_id' "$out"); uuid=$(jq -r '.outcomes[0].tracked_identity_uuid' "$out")
for d in deploy verify; do
  f=general/$d/20261219_DML_ADD_DATING_SAMPLE_TYPE.sql
  grep -q "$uuid" "$f" && grep -qw "$id" "$f" && ! grep -q ':= null' "$f" && echo "$d ok"
done
```

**`V-8`,** with `PGHOST`, `PGPORT`, `PGUSER` (read-only role) and `PGDATABASE` set:

```bash
psql -X -w -v ON_ERROR_STOP=1 -f general/verify/20261219_DML_ADD_DATING_SAMPLE_TYPE.sql && echo "verified"
diff <(psql -X -w -At -F' ' -c "select sample_type_id, sample_type_uuid from tbl_sample_types where type_name = 'Dating sample'") <(echo "$id $uuid") && echo "row equals SIMS"
psql -X -w -At -c "select change from sqitch.changes where change = '20261219_DML_ADD_DATING_SAMPLE_TYPE'"
diff <(grep '^tbl_' /tmp/before.csv) <(grep '^tbl_' /tmp/after.csv)
```

The last comparison is for staging. In the rehearsal, it can be left out.

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Policy with the decided operations | `config/identity_policy.yml` in `sead_authority_service` | `T1.1` | `V-1` |
| Changed tests | `test_capabilities.py`, `test_policy.py`, `test_policy_check.py`, `test_service_integration.py` in `tests/identity/` | `T1.1` | `V-1`, `V-2` |
| Documentation and release | `docs/SIMS/OPERATIONS.md`; an Authority Service release | `T1.2` | `V-2` |
| Updated services | Authority Service, Shape Shifter and its target model files on the host | `T2.1`, `T2.2`, `T2.3` | `V-3` |
| Test change request | `20261219_DML_ADD_DATING_SAMPLE_TYPE.sql` in `general/deploy/`, `general/verify/` and `general/revert/`, `NEW` on `dev`; `general/sqitch.plan` | `T3.1`, `T3.2`, `T5.2` | `V-7`, `V-9` |
| Rehearsal | container `sead-cutover-phase7`, temporary | `T3.3` | `V-4` |
| Policy on the host | `~/container/config/identity_policy.yml` of the deployment account | `T4.1`, `T4.2` | `V-5` |
| Live allocation | a confirmed Binding Set in SIMS, linked to the change | `T5.1` | `V-7` |
| Deployed test change request | `sead_staging` | `T5.3` | `V-6`, `V-8` |
| Gate 7 result | this plan, the cutover proposal, the phase plan and the lifecycle proposal | `T5.4` | `V-10` |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| Area 1: Policy file | Done | The phase 3 release | `T1.1` and `T1.2` done 2026-12-29; released in Authority Service v2.5.0 |
| Area 2: Running services | Done | Gate 3, Area 1 | `T2.1` done with v2.5.0, `T2.2` with 2.19.0, and `T2.3`, all 2026-12-29 |
| Area 3: Write and rehearse | Done | `T1.1`; gate 6 and the release of `CR_s` for `T3.3` | `T3.2` done 2026-12-19, `T3.1` and `T3.3` done 2026-12-29 |
| Area 4: Turn on allocation | Done | Gate 6, Areas 1 to 3 | `T4.2` done early and `T4.1` done, both 2026-12-29. `V-5` and `V-6` pass |
| Area 5: Deploy and pass the gate | Done | Area 4 | `T5.1` to `T5.4` done 2026-12-29. Gate 7 passed |

## Definition Of Done

* [x] `PH7-AC-1` to `PH7-AC-3` have the results listed in Acceptance-Criteria Coverage.
* [x] `V-1` to `V-10` pass, with dates recorded, and the last `V-5` ran before the deployment.
* [x] Gate 6 was recorded as passed before Area 4 started.
* [x] The behavior listed under "Must keep working" still has passing tests.
* [x] The policy on the host equals the released file.
* [x] No ID or UUID from the rehearsal is in a repository or a shared database, and the container and the copy of the identity database are removed.
* [x] The temporary caller `gate-7`, its hash and its token are removed from the host.
* [x] The gate 7 result is recorded, with owner and date.
* [x] Deviations from this plan are recorded under the task they belong to.
* [x] No open question affects the result.

## Risks And Open Questions

No open question changes the work.

- **Decided 2026-12-29: how the steps use caller tokens.** The release from `T1.2` will contain [sead_authority_service#182](https://github.com/humlab-sead/sead_authority_service/pull/182), which this plan was written without. The service then needs a token and a grant for every request except `GET /is_alive`. Shape Shifter gets its token first (`T2.2`), and the host gets the `api_access` block and the hashes with the release (`T2.1`). `V-3` no longer reads `/openapi.json`, which no caller may read. `V-5` sends an operator token, which the policy check supports since [sead_authority_service#185](https://github.com/humlab-sead/sead_authority_service/pull/185). The test change request uses a temporary caller (`T5.1`), also in the rehearsal (`T3.3`).
- **Projects could deliver before their checklist.** When allocation is on, a project with a saved pair can run a delivery if the registration token is set. It would not make SEAD inconsistent, but it fixes the scope name and the registered keys for good. Recommendation: set the token only when the first project reaches step 6 of its checklist. **Checked 2026-12-29:** it is set in Shape Shifter, and allocation is on (`T4.2`), so a run would allocate permanent IDs. It stays set, because only Roger Mähler dispatches change requests and plans none in the near future. If anyone else is to dispatch, first remove the token or tell the project users to wait.
- **The test does not use Shape Shifter.** The gate proves allocation, the policy and the coverage check on the real systems. Deliveries from Shape Shifter are proved on disposable databases in phase 3, and on the real ones with the first project in phase 8.
- **A build from empty lacks the sample type until the change is tagged.** `bin/deploy-staging` deploys up to a tag. Copies of staging have the row. Include the change in the next `sead_change_control` release.
- **A restore of the identity database to a time before `T5.1`** would let SIMS issue the same ID again. The backup in `T4.1` is for faults found before `T5.1`. After that, follow "Restoring an older backup" in `docs/SIMS/OPERATIONS.md` in `sead_authority_service`.
- **The public address of the Authority Service has the wrong certificate,** as seen from the host on 2026-12-19. Clients that check certificates cannot use that address. It does not affect this phase, but check which address Shape Shifter uses before phase 8.
- **`submission_task` needs a person to confirm it.** It keeps `auto_confirm: false`. A Binding Set with any shared type needs confirmation anyway, so this changes little. It can be changed later without affecting issued IDs.
