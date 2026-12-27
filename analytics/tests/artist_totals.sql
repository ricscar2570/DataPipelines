select day,sum(plays) as n from {{ ref('artist_rank') }} group by day
having count(distinct position) <> count(*) or min(position) <> 1 or max(position) <> count(*)
union all
(select day,sum(plays) as n from {{ ref('artist_rank') }} group by day
 except select day,sum(plays) from {{ ref('daily_activity') }} group by day)
