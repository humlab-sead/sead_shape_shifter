-- Resets every sequence that is owned by a column of a table outside the entity set.
-- Run it once, on the finished database, before the dump. It is not part of the Sqitch plan.
begin;
do $$
declare
    v record;
    v_highest bigint;
begin
    for v in
        select s.oid::regclass as sequence_name, t.oid::regclass as table_name, a.attname as column_name
        from pg_class s
        join pg_depend d on d.classid = 'pg_class'::regclass and d.objid = s.oid
            and d.refclassid = 'pg_class'::regclass and d.deptype in ('a', 'i')
        join pg_class t on t.oid = d.refobjid
        join pg_attribute a on a.attrelid = t.oid and a.attnum = d.refobjsubid
        where s.relkind = 'S' and not exists (
            select from public.tbl_tracked_entity_types e where t.oid = format('public.%I', e.table_name)::regclass)
    loop
        execute format('select max(%I) from %s', v.column_name, v.table_name) into v_highest;
        perform setval(v.sequence_name, greatest(coalesce(v_highest, 1), 1), coalesce(v_highest, 0) >= 1);
    end loop;
end $$;
commit;
