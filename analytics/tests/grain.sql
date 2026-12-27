select day,plan from {{ ref('daily_activity') }} group by 1,2 having count(*) <> 1
