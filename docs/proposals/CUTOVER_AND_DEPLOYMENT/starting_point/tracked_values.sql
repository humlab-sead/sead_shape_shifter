begin isolation level repeatable read read only;
select string_agg(format('select %L, %I::text, %I::text from public.%I', t.entity_type, a.attname, t.uuid_column_name, t.table_name), ' union all ')
from tbl_tracked_entity_types t
join pg_index i on i.indrelid = format('public.%I', t.table_name)::regclass and i.indisprimary
join pg_attribute a on a.attrelid = i.indrelid and a.attnum = i.indkey[0] \gexec
commit;
