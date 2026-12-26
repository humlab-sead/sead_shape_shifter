\pset format unaligned
\pset tuples_only on
select 'rel', n.nspname, c.relkind, c.relname, pg_get_userbyid(c.relowner), (select string_agg(a::text, ',' order by a::text) from unnest(c.relacl) a) from pg_class c join pg_namespace n on n.oid=relnamespace where nspname !~ '^pg_' and nspname<>'information_schema' and relkind in ('r','v','m','S','p') order by 2,3,4;
select 'schema', nspname, pg_get_userbyid(nspowner), (select string_agg(a::text, ',' order by a::text) from unnest(nspacl) a) from pg_namespace where nspname !~ '^pg_' order by 2;
select 'fn', n.nspname, p.proname, pg_get_function_identity_arguments(p.oid) from pg_proc p join pg_namespace n on n.oid=pronamespace where nspname !~ '^pg_' and nspname<>'information_schema' order by 2,3,4;
select 'def', table_name, column_name, column_default from information_schema.columns where table_schema='public' and column_default is not null order by 2,3;
select 'trg', tgrelid::regclass, tgname from pg_trigger where not tgisinternal order by 2,3;
