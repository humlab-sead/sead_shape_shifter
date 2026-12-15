# Add An Info Tab To The Reconciliation Decision Pane

## Status

- **Implemented** (branch `reconciliation-info-tab`; merged in [PR #913](https://github.com/humlab-sead/sead_shape_shifter/pull/913)). The Authority Service change is merged in [PR #90](https://github.com/humlab-sead/sead_authority_service/pull/90). See the [task plan](RECONCILIATION_INFO_TAB_TASK_PLAN.md).
- Scope: the reconciliation decision pane, one new Shape Shifter backend endpoint, and one added key in a SEAD Authority Service response.
- Goal: a reviewer can compare the source row with the matched SEAD record, and read the row's saved and unsaved state, without leaving the pane.
- Validation: backend, Authority Service and frontend tests, type check and lint passed before merging. The manual browser check, with a site that has coordinates and a record type without them, was not done.
- Remaining follow-up: the details endpoint described in this proposal (`/records/{type}/details` for every type, including `site`) is not built; the Info tab still reads the `json` key of `/flyout/entity`.

## Summary

Add an **Info** tab as the first tab of the decision pane. It shows the source values beside the values of the matched SEAD record, the row's saved and unsaved decision, and every column of the source row.

The record values come from the Authority Service endpoint `/flyout/entity`, which gets a new `json` key next to its `html` key. Shape Shifter reads that key through a new backend endpoint.

## Problem

- A reviewer judges a candidate mostly on its name, ID and score. For a site, the coordinates, national site identifier and place names that took part in matching are not shown, so the reviewer cannot tell why a candidate scored as it did.
- The reconcile response for sites contains `id`, `name`, `type`, `score` and `match` for each candidate. It has no description, coordinates or distance.
- The record details endpoint used by Search and Browse (`/records/{type}/details`) does not offer the `site` type.
- A target ID that is already staged, saved or current appears as a number, sometimes with a name, and nothing more.
- The pane header combines two states in text such as "key: lager · saved proposed" and "Staged Accept: Layer (5)". It is hard to tell which is saved and which is not.
- The pane shows the row's search label and key, not the rest of the source row.

## Scope

- The Info tab and the pane header text it replaces.
- One Shape Shifter backend endpoint that returns one SEAD record as data.
- The `json` key in the Authority Service response from `/flyout/entity`.

## Non-Goals

- A score breakdown by name, national ID, distance and place name. It was considered and declined: values shown side by side are enough.
- Changes to the Authority Service details endpoints (`/records/{type}/details`). They will be extended later; this document records what Shape Shifter needs from them.
- Changes to scoring, matching, decisions or the saved sidecar.
- Fetching record details for the whole grid or the whole candidate list.

The change would be a failure if opening the tab slowed down accepting candidates, or if a missing or failing details response stopped matching or deciding.

## Constraints

- Keep Candidates as the default tab for a row that has candidates.
- Shape Shifter must not display HTML from the Authority Service, or read values out of it.
- An Authority Service without the `json` key must keep working for everything except the record values.
- Do not show planned or inferred values as SEAD values. A value that was not returned is shown as `—`.

## Proposed Design

### Authority Service

`render_flyout_preview` in `src/suggest.py` already holds the record values in `details` before it builds the HTML. Return them as well:

```python
return {"id": uri, "html": html, "json": jsonable_encoder(details)}
```

```json
{
  "id": "https://w3id.org/sead/id/site/5112",
  "html": "<div ...>",
  "json": {
    "ID": 5112,
    "Name": "Birka",
    "Description": "Sediments from lake contemporary with Viking town.",
    "Latitude": 59.33621,
    "Longitude": 17.545465,
    "National ID": null,
    "place_names": "Sweden, Uppland"
  }
}
```

- `json` has every column of the type's `details_sql`, in full. The five-field limit and the 60-character cut apply only to the HTML.
- Empty values are included as `null`.
- Keys are the `details_sql` column titles, unchanged. Renaming the SQL columns would also change the labels in the HTML previews.
- `jsonable_encoder` is required for values such as database decimals.
- Add a test for the new key, including a decimal value and a `null` value.

OpenRefine is expected to ignore the extra key. This has not been tried against a running OpenRefine.

### Shape Shifter Backend

Add an endpoint that returns one record of the specification's remote type:

```text
GET /api/v1/projects/{project_name}/reconciliation/{entity_name}/{target_field}/selection/records/{target_id}
```

It requires `project:read`, like the other `selection` routes.

```json
{
  "target_id": 5112,
  "type": "site",
  "name": "Birka",
  "description": "Sediments from lake contemporary with Viking town.",
  "fields": {
    "latitude": 59.33621,
    "longitude": 17.545465,
    "national_id": null,
    "place_name": "Sweden, Uppland"
  }
}
```

- The backend builds the record URI from the manifest's `identifierSpace`, the specification's remote type and the target ID: `{identifierSpace}{type}/{target_id}`. The frontend sends only the numeric ID.
- It calls `/flyout/entity` and reads only `json`. The client already has `get_entity_preview()` for this call.
- It does not use the record selection capabilities, so it works for `site`.
- `name` is the first of `Name`, `Place Name`, `Region` or `Title` that is present, otherwise `null`. `description` is `Description`.
- `fields` holds the other columns except `ID`. `Latitude`, `Longitude`, `National ID` and `place_names` are renamed to the property IDs `latitude`, `longitude`, `national_id` and `place_name`. Other keys are passed on unchanged.

| Authority Service result | Shape Shifter result |
|---|---|
| Response with `json` | The record |
| Response without `json` | Error saying the service does not provide record values |
| 400 | Record not found. The service also answers 400 when the details query fails, so the two cannot be told apart. |
| 500, timeout or no connection | Error saying the service could not return the record |

Error messages must not repeat the service's exception text.

### Info Tab

**Info** is the first tab. The default tab does not change: Candidates when the row has candidates.

```text
INFO | CANDIDATES (3) | SEARCH | BROWSE

Compare                 Source row          SEAD: Birka (5112), selected candidate
  Name                  Birka               Birka
  latitude    (lat)     59.3350             59.33621
  longitude   (lon)     17.5440             17.545465
  place_name  (parish)  Adelsö              Sweden, Uppland
  national_id           —                   —
  Distance                                  0.16 km
  Description                               Sediments from lake contemporary with ...

Status
  Saved:      Proposed
  Unsaved:    Accept Birka (5112)
  Current ID: —
  Notes:      —

Source row
  <every column of the selected row, with full values>
```

**Selection and Accept**

- Today, changing tabs clears the selection. Opening Info must keep it, and so must going back to the tab it was made in. A new selection replaces it, and changing rows clears it.
- While Info is open, Accept stages the selected record. It is disabled when the tab shows a staged, saved or current target ID without a selection.
- The other footer buttons work as they do on the other tabs.

**Compare**

- The SEAD record is the one selected in the pane (a candidate, or a search or browse result). With no selection it is the staged target ID, then the saved one, then the current one. The column heading says which.
- The first line compares the search label (`target_field`) with the record name.
- Each entry in the specification's `property_mappings` (property ID to source column) gets a line, with the source value beside the record field of the same ID. A property with no matching record field, such as `country`, shows `—` on the SEAD side.
- Record fields that no property maps to follow, with the source side empty.
- When both sides have a numeric latitude and longitude, show the distance between them. Nothing else is marked as matching or differing.
- With no target ID, show the source values and say that there is no record to compare with.

**Status**

- The saved decision, the unsaved (staged) decision, the current ID with its source, and the saved notes, each on its own labelled line. A grouped row names its parent.
- The pane header keeps the search label and key and drops the saved and staged sentences. While a row has an unsaved decision, the header shows a short **Unsaved** chip, so the state stays visible from the other tabs.

**Source row**

- Every column of the preview row, except the fields that reconciliation adds (`local_key_value`, `status`, `target_id`, `candidates` and so on). Long values wrap.

**Loading**

- A record is requested only while the Info tab is open, one at a time, and kept in memory for the open review so that going back to it does not request it again.
- A late response for a record that is no longer shown is ignored.
- If the request fails, Compare shows the reason and the source values. Status and Source row do not depend on it.

## Alternatives Considered

| Approach | Trade-off | Decision |
|---|---|---|
| A. Fill `fields` in `/records/{type}/details` and offer `site` there | The proper long-term shape, but needs work on each record type in the Authority Service | Later |
| B. Show the preview HTML in the pane | No change to the service, but the values cannot be placed beside the source values, and the HTML has fixed light styling | Rejected |
| C. Read the values out of the preview HTML | No change to the service, but depends on its layout and labels; values are not escaped, and empty values are left out | Rejected |
| D. Add a `json` key to `/flyout/entity` | A small change in the service and complete values; the keys are display titles that Shape Shifter has to map | **Chosen** |

## What The Details Endpoint Should Return Later

So that only the backend's fetch has to change when the Info tab moves to `/records/{type}/details`:

- every type that can be reconciled is available there, including `site`
- `name` and `description` for each record
- `fields` keyed by property ID (`latitude`, `longitude`, `national_id`, `place_name`, and so on), with empty values as `null`

## Risks And Tradeoffs

- The `json` keys follow SQL column titles. A renamed column would move that value out of its compared line and list it as an unmapped field.
- The tab shows the values stored in SEAD. It does not show how much each one contributed to the score.
- The source row can have many columns. Source row is last so that it does not push the comparison out of view.
- Removing the staged sentence from the header makes the decision less visible outside the Info tab. The chip and the grid's status icon remain.

## Testing And Validation

- Authority Service: `/flyout/entity` returns `json` with all columns, a decimal value and a `null` value; `html` is unchanged.
- Shape Shifter backend: success, key renaming, name fallback, each failure in the table above, invalid target ID and denied access; `uv run pytest backend/tests/authorization/test_route_authentication.py`.
- Frontend: tab order and default tab; which record is compared; mapped and unmapped lines; distance shown only with two complete coordinate pairs; status lines; failed request.
- Manual check in a browser for one site with coordinates and one record type without them.

## Acceptance Criteria

- `P-AC-1` For a site candidate selected in the pane, the Info tab shows its name, description, coordinates, national site identifier and place names beside the mapped source values.
- `P-AC-2` The distance between the two coordinate pairs is shown when both are complete, and not otherwise.
- `P-AC-3` With no selection, the tab shows the staged, saved or current target record, in that order, and says which.
- `P-AC-4` Saved decision, unsaved decision and current ID are shown on separate labelled lines.
- `P-AC-5` Every source column of the selected row can be read in full.
- `P-AC-6` With an Authority Service that returns no `json` key, the tab says that record values are unavailable, and matching and deciding work as before.
- `P-AC-7` No record is requested until the Info tab is open.
- `P-AC-8` A candidate or record selected before opening Info stays selected, and Accept on the Info tab stages that record.

## Recommended Delivery Order

1. Authority Service: the `json` key and its test.
2. Shape Shifter backend endpoint, models, route inventory and tests.
3. Info tab and header change.
4. User documentation in `docs/USER_GUIDE.md` and `docs/other/RECONCILIATION_GUIDE.md`.

## Final Recommendation

Build the Info tab on the `json` key of `/flyout/entity`. It needs little from the Authority Service now, and moving to the details endpoint later changes only one backend call.
