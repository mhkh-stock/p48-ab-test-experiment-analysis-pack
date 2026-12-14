-- P48 schema: experiment aggregates as landed (SAMPLE).
-- Grain: one row per experiment x date x arm x device x customer_type.
-- Sums and sums of squares are kept so means, variances and Welch
-- t-tests for revenue-per-visitor and latency can be recomputed
-- exactly from the aggregate, without visitor-level rows.

DROP TABLE IF EXISTS daily_segments;
DROP TABLE IF EXISTS other_experiments;

CREATE TABLE daily_segments (
    experiment_id       TEXT    NOT NULL,
    date                TEXT    NOT NULL,   -- ISO date, PKT
    weekday             TEXT    NOT NULL,
    arm                 TEXT    NOT NULL CHECK (arm IN ('control','treatment')),
    device              TEXT    NOT NULL CHECK (device IN ('mobile','desktop')),
    customer_type       TEXT    NOT NULL CHECK (customer_type IN ('new','returning')),
    assigned_visitors   INTEGER NOT NULL CHECK (assigned_visitors >= 0),
    conversions         INTEGER NOT NULL CHECK (conversions >= 0),
    revenue_pkr         INTEGER NOT NULL CHECK (revenue_pkr >= 0),
    revenue_sumsq_pkr2  INTEGER NOT NULL CHECK (revenue_sumsq_pkr2 >= 0),
    refunded_orders     INTEGER NOT NULL CHECK (refunded_orders >= 0),
    page_errors         INTEGER NOT NULL CHECK (page_errors >= 0),
    latency_sum_ms      INTEGER NOT NULL CHECK (latency_sum_ms >= 0),
    latency_sumsq_ms2   INTEGER NOT NULL CHECK (latency_sumsq_ms2 >= 0),
    PRIMARY KEY (experiment_id, date, arm, device, customer_type),
    CHECK (conversions <= assigned_visitors),
    CHECK (refunded_orders <= conversions),
    CHECK (page_errors <= assigned_visitors),
    CHECK (conversions > 0 OR (revenue_pkr = 0
                               AND revenue_sumsq_pkr2 = 0)),
    -- sums of squares must be attainable from real per-visitor
    -- values (sumsq >= sum^2/n), else every Welch variance is wrong
    CHECK (conversions = 0
           OR revenue_sumsq_pkr2 * conversions
              >= revenue_pkr * revenue_pkr),
    CHECK (assigned_visitors = 0
           OR latency_sumsq_ms2 * assigned_visitors
              >= latency_sum_ms * latency_sum_ms)
);

CREATE TABLE other_experiments (
    experiment_id           TEXT    NOT NULL,
    arm                     TEXT    NOT NULL CHECK (arm IN ('control','treatment')),
    assigned_visitors       INTEGER NOT NULL CHECK (assigned_visitors >= 0),
    conversions             INTEGER NOT NULL CHECK (conversions >= 0),
    planned_treatment_share REAL    NOT NULL
                            CHECK (planned_treatment_share > 0
                                   AND planned_treatment_share < 1),
    note                    TEXT,
    PRIMARY KEY (experiment_id, arm),
    CHECK (conversions <= assigned_visitors)
);

-- Arm totals for the main experiment: the one place totals are defined.
CREATE VIEW v_arm_totals AS
SELECT arm,
       SUM(assigned_visitors)  AS assigned,
       SUM(conversions)        AS conversions,
       SUM(revenue_pkr)        AS revenue_pkr,
       SUM(revenue_sumsq_pkr2) AS revenue_sumsq_pkr2,
       SUM(refunded_orders)    AS refunded_orders,
       SUM(page_errors)        AS page_errors,
       SUM(latency_sum_ms)     AS latency_sum_ms,
       SUM(latency_sumsq_ms2)  AS latency_sumsq_ms2
FROM daily_segments
GROUP BY arm;

CREATE VIEW v_segment_totals AS
SELECT device, customer_type, arm,
       SUM(assigned_visitors) AS assigned,
       SUM(conversions)       AS conversions,
       SUM(revenue_pkr)       AS revenue_pkr
FROM daily_segments
GROUP BY device, customer_type, arm;

CREATE VIEW v_daily_totals AS
SELECT date, weekday, arm,
       SUM(assigned_visitors) AS assigned,
       SUM(conversions)       AS conversions,
       SUM(revenue_pkr)       AS revenue_pkr
FROM daily_segments
GROUP BY date, weekday, arm;
