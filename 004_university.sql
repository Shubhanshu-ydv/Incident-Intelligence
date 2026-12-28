-- Retain earlier conversations, without allowing them to supply old ticket context.
alter table sessions add column if not exists corpus text not null default 'legacy';
alter table sessions alter column corpus set default 'CU-2.1';
create index if not exists incident_service_filter on incidents(affected_system,status);
create index if not exists incident_place_filter on incidents(location,room);
