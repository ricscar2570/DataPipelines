with expected as (
 select day,plan,count(*) as plays,count(distinct listener) as listeners,sum(duration_ms) as ms
 from {{ source('landing','plays') }} group by day,plan
)
select * from expected e full join {{ ref('daily_activity') }} a using(day,plan)
where e.plays is distinct from a.plays or e.listeners is distinct from a.listeners
   or e.ms is distinct from a.listening_ms
