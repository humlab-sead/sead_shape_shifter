begin isolation level repeatable read read only;
\echo defaults on ID and UUID columns of the entity set: expect 71 | 0 | 0
select count(*) as tables, count(*) filter (where i.column_default is not null or i.is_identity = 'YES') as id_defaults,
       count(*) filter (where u.column_default is not null) as uuid_defaults
from tbl_tracked_entity_types t
join pg_index x on x.indrelid = format('public.%I', t.table_name)::regclass and x.indisprimary
join pg_attribute a on a.attrelid = x.indrelid and a.attnum = x.indkey[0]
join information_schema.columns i on i.table_schema = 'public' and i.table_name = t.table_name and i.column_name = a.attname
join information_schema.columns u on u.table_schema = 'public' and u.table_name = t.table_name and u.column_name = t.uuid_column_name;
\echo sequences that do not return highest ID + 1, or 1 for an empty table: expect no rows
select string_agg(format('select %L as sequence, (select case when is_called then last_value + %s else last_value end from %s) as next_value, (select max(%I)::bigint from %s) as highest_id',
         s.oid::regclass, q.seqincrement, s.oid::regclass, a.attname, t.oid::regclass), ' union all ') as queries
from pg_class s join pg_sequence q on q.seqrelid = s.oid
join pg_depend d on d.classid = 'pg_class'::regclass and d.objid = s.oid and d.refclassid = 'pg_class'::regclass and d.deptype in ('a', 'i')
join pg_class t on t.oid = d.refobjid join pg_attribute a on a.attrelid = t.oid and a.attnum = d.refobjsubid
where s.relkind = 'S' and not exists (select from tbl_tracked_entity_types e where t.oid = format('public.%I', e.table_name)::regclass) \gset
select * from (:queries) as state where case when highest_id is null then next_value <> 1 else next_value <= highest_id end order by 1;
commit;
