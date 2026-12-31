-- Reads the row count and highest ID of each tracked table, and the last deployed change of each Sqitch project.
-- Writes nothing: it runs in one read-only transaction, so all counts are from the same moment.
\set QUIET on
\pset format csv
begin isolation level repeatable read read only;
select now() as taken_at, current_database() as database_name, current_setting('server_version') as server_version;
select string_agg(format('select %L as table_name, %s from %s', t.name,
         case when k.attname is null then '''TABLE OR ID MISSING'' as id_column, null::bigint as row_count, null::bigint as highest_id'
              else format('%L as id_column, count(*) as row_count, max(%I)::bigint as highest_id', k.attname, k.attname) end,
         case when k.attname is null then '(select 1) as nothing' else format('public.%I', t.name) end),
       ' union all ') || ' order by 1'
from unnest(string_to_array(:'tables', ',')) as t(name)
left join pg_index i on i.indrelid = to_regclass(format('public.%I', t.name)) and i.indisprimary and i.indnatts = 1
left join pg_attribute k on k.attrelid = i.indrelid and k.attnum = i.indkey[0] \gexec
select project, change as last_deployed_change, committed_at, number_of_changes
from (select project, change, committed_at, count(*) over (partition by project) as number_of_changes,
             row_number() over (partition by project order by committed_at desc) as position
      from sqitch.changes) as deployed
where position = 1 order by committed_at desc;
commit;
