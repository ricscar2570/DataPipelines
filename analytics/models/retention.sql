with activity as (
  select distinct listener,date_trunc('month',day)::date as active_month
  from {{ source('landing','plays') }}
), cohorts as (
  select *,min(active_month) over(partition by listener) as cohort from activity
), counts as (
  select cohort,date_diff('month',cohort,active_month) as months_since_join,
         count(*) as active_users
  from cohorts group by 1,2
)
select *, active_users / first_value(active_users) over(
  partition by cohort order by months_since_join) as retention
from counts
