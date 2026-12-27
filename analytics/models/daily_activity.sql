{{ config(materialized='incremental', incremental_strategy='delete+insert', unique_key='day', on_schema_change='fail') }}
-- Replace entire dirty days, including older partitions receiving late events.
with dirty as (
  select distinct day from {{ source('landing', 'plays') }}
  {% if is_incremental() %}
    where batch_seq > (select coalesce(max(last_batch),0) from {{ this }})
  {% endif %}
)
select day, plan, count(*) as plays, count(distinct listener) as listeners,
       sum(duration_ms)::bigint as listening_ms, max(batch_seq)::bigint as last_batch
from {{ source('landing','plays') }} join dirty using(day)
group by day, plan
