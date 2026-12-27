with totals as (
  select day, artist, count(*) as plays, sum(duration_ms)::bigint as listening_ms
  from {{ source('landing','plays') }}
  group by day, artist
)
select day,artist,plays,listening_ms,
       row_number() over(partition by day order by plays desc,artist) as position
from totals
