#!/bin/bash
# Lists rows that the first database has and the second lacks. Reads both, writes to neither.
# Compares the columns that both have, without UUIDs, date_updated and single-column primary keys.
# usage: rows_only_in_first.sh "<connection 1>" "<connection 2>" <output file>
set -euo pipefail
export LC_ALL=C PGOPTIONS="-c default_transaction_read_only=on"
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
q() { psql -X -w -qAt -v ON_ERROR_STOP=1 "$@"; }
both() { local a b; "$1" "$first" 1 & a=$!; "$1" "$second" 2 & b=$!; wait "$a"; wait "$b"; }
columns() { q "$1" <<'SQL' | sort > "$work/columns$2"; }
select n.nspname || '.' || c.relname || '|' || a.attname
from pg_class c join pg_namespace n on n.oid = c.relnamespace join pg_attribute a on a.attrelid = c.oid
where c.relkind = 'r' and n.nspname !~ '^pg_' and n.nspname not in ('information_schema', 'sqitch')
  and a.attnum > 0 and not a.attisdropped and a.atttypid <> 'uuid'::regtype and a.attname <> 'date_updated'
  and not exists (select from pg_index i where i.indrelid = c.oid and i.indisprimary and i.indnatts = 1 and i.indkey[0] = a.attnum)
SQL
rows() { q "$1" -f "$work/rows.sql" | sort > "$work/rows$2"; }
first=$1 second=$2
both columns
echo "Tables only in the first database:"
comm -23 <(cut -d'|' -f1 "$work/columns1" | sort -u) <(cut -d'|' -f1 "$work/columns2" | sort -u)
echo "Columns only in the first database:"; comm -23 "$work/columns1" "$work/columns2"
comm -12 "$work/columns1" "$work/columns2" | awk -F'|' '
  {list[$1] = list[$1] (list[$1] ? ", " : "") "\"" $2 "\""}
  END {for (t in list) {split(t, p, "."); printf "select '\''%s'\'' || chr(9) || row_to_json(r) from (select %s from \"%s\".\"%s\") r;\n", t, list[t], p[1], p[2]}}' > "$work/rows.sql"
both rows
comm -23 "$work/rows1" "$work/rows2" > "$3"
echo "Rows only in the first database, by table:"; cut -f1 "$3" | uniq -c
