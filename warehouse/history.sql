-- Only rebuild histories touched by this batch. The FK is deferred until commit.
DELETE FROM dim_listener WHERE listener IN (SELECT listener FROM changed);
WITH observations AS (
 SELECT f.listener,ts_ms,observed_plan,
        lag(observed_plan) OVER (PARTITION BY f.listener ORDER BY ts_ms,event_id) AS prior
 FROM changed c CROSS JOIN fact_play f ON f.listener=c.listener
), boundaries AS (
 SELECT listener,ts_ms,observed_plan FROM observations WHERE prior IS NULL OR prior<>observed_plan
)
INSERT INTO dim_listener(listener,valid_from,valid_to,plan)
 SELECT listener,ts_ms,lead(ts_ms) OVER(PARTITION BY listener ORDER BY ts_ms),observed_plan
 FROM boundaries;
UPDATE fact_play SET valid_from=(
 SELECT max(d.valid_from) FROM dim_listener d
 WHERE d.listener=fact_play.listener AND d.valid_from<=fact_play.ts_ms
) WHERE listener IN (SELECT listener FROM changed);
