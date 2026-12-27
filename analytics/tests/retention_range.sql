select * from {{ ref('retention') }}
where retention <= 0 or retention > 1 or (months_since_join = 0 and retention <> 1)
