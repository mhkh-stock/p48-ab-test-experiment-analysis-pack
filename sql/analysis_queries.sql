-- P48 analysis queries (SQLite). All read the views in data/schema.sql.
-- Statistics (z/t/p/CI) are computed in src/analysis.py; SQL owns the
-- aggregation so totals are defined once.

-- 1. Arm totals with headline rates.
SELECT arm, assigned, conversions,
       ROUND(100.0 * conversions / assigned, 3)        AS conversion_pct,
       ROUND(1.0 * revenue_pkr / assigned, 2)          AS revenue_per_visitor,
       ROUND(1.0 * revenue_pkr / conversions, 2)       AS aov_pkr,
       ROUND(100.0 * refunded_orders / conversions, 3) AS refund_pct,
       ROUND(100.0 * page_errors / assigned, 3)        AS page_error_pct,
       ROUND(1.0 * latency_sum_ms / assigned, 1)       AS mean_latency_ms
FROM v_arm_totals
ORDER BY arm;

-- 2. SRM inputs: observed vs planned 50/50 split.
SELECT arm, assigned,
       ROUND(100.0 * assigned / SUM(assigned) OVER (), 2) AS share_pct
FROM v_arm_totals
ORDER BY arm;

-- 3. Segment conversion by device.
SELECT device, arm, SUM(assigned) AS assigned, SUM(conversions) AS conversions,
       ROUND(100.0 * SUM(conversions) / SUM(assigned), 3) AS conversion_pct
FROM v_segment_totals
GROUP BY device, arm
ORDER BY device, arm;

-- 4. Segment conversion by customer type.
SELECT customer_type, arm, SUM(assigned) AS assigned,
       SUM(conversions) AS conversions,
       ROUND(100.0 * SUM(conversions) / SUM(assigned), 3) AS conversion_pct
FROM v_segment_totals
GROUP BY customer_type, arm
ORDER BY customer_type, arm;

-- 5. Daily conversion by arm (the peeking picture, raw).
SELECT date, weekday, arm, assigned, conversions,
       ROUND(100.0 * conversions / assigned, 2) AS conversion_pct
FROM v_daily_totals
ORDER BY date, arm;

-- 6. Weekday pattern (why the run is whole weeks).
SELECT weekday, arm, SUM(assigned) AS assigned,
       SUM(conversions) AS conversions,
       ROUND(100.0 * SUM(conversions) / SUM(assigned), 3) AS conversion_pct
FROM v_daily_totals
GROUP BY weekday, arm
ORDER BY CASE weekday WHEN 'Mon' THEN 1 WHEN 'Tue' THEN 2 WHEN 'Wed' THEN 3
                      WHEN 'Thu' THEN 4 WHEN 'Fri' THEN 5 WHEN 'Sat' THEN 6
                      ELSE 7 END, arm;

-- 7. Weekly lift (novelty check).
SELECT CAST((julianday(date)
             - julianday((SELECT MIN(date) FROM v_daily_totals)))
            / 7 AS INTEGER) + 1 AS week,
       arm, SUM(assigned) AS assigned, SUM(conversions) AS conversions,
       ROUND(100.0 * SUM(conversions) / SUM(assigned), 3) AS conversion_pct
FROM v_daily_totals
GROUP BY week, arm
ORDER BY week, arm;

-- 8. The broken and underpowered experiments, side by side.
SELECT experiment_id, arm, assigned_visitors, conversions,
       ROUND(100.0 * conversions / assigned_visitors, 3) AS conversion_pct,
       note
FROM other_experiments
ORDER BY experiment_id, arm;
