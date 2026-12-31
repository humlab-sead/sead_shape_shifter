#!/bin/bash
# Compares the rows of every tracked table in two databases by ID. Reads both, writes to neither.
# Leaves out the row's own UUID, date_updated, and event_date of submission tasks, which can be the build time.
# usage: compare_tracked_rows.sh "<connection 1>" "<connection 2>" <output file>
set -euo pipefail
export LC_ALL=C PGOPTIONS="-c default_transaction_read_only=on"
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
rows() {
  psql -X -w -qAt -v ON_ERROR_STOP=1 "$1" <<'SQL' | sort > "$work/rows$2"
select format('select %L || chr(9) || %I || chr(9) || (to_jsonb(r) - %L::text[])::text from public.%I r;',
              t.entity_type, a.attname,
              array[t.uuid_column_name, 'date_updated'] || case when t.entity_type = 'submission_task' then array['event_date'] else '{}' end,
              t.table_name)
from tbl_tracked_entity_types t
join pg_index i on i.indrelid = format('public.%I', t.table_name)::regclass and i.indisprimary
join pg_attribute a on a.attrelid = i.indrelid and a.attnum = i.indkey[0] \gexec
SQL
}
rows "$1" 1 & a=$!; rows "$2" 2 & b=$!; wait "$a"; wait "$b"
wc -l < "$work/rows1"; wc -l < "$work/rows2"
diff "$work/rows1" "$work/rows2" > "$3" && echo "No difference" || { echo "Different lines, by entity type:"; grep '^[<>]' "$3" | cut -f1 | sort | uniq -c; }
