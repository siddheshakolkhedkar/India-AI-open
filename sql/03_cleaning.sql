-- This script runs inside the pipeline transaction. Only clean tables persist.
CREATE OR REPLACE TEMP MACRO phase3_trim(v) AS
    nullif(regexp_replace(v, '^[[:space:]]+|[[:space:]]+$', '', 'g'), '');

CREATE OR REPLACE TEMP MACRO phase3_city(v) AS (
    CASE lower(phase3_trim(v))
        WHEN 'bengaluru' THEN 'Bengaluru' WHEN 'bangalore' THEN 'Bengaluru' WHEN 'blr' THEN 'Bengaluru'
        WHEN 'mumbai' THEN 'Mumbai' WHEN 'bombay' THEN 'Mumbai'
        WHEN 'hyderabad' THEN 'Hyderabad' WHEN 'hyd' THEN 'Hyderabad'
        WHEN 'gurugram' THEN 'Gurugram' WHEN 'gurgaon' THEN 'Gurugram'
    END
);

CREATE OR REPLACE TEMP MACRO phase3_money(v) AS (
    CASE WHEN regexp_full_match(phase3_trim(v), '[+-]?[0-9]+([.][0-9]{1,2}0*)?')
        THEN TRY_CAST(v AS DECIMAL(18, 2)) END
);

CREATE OR REPLACE TEMP MACRO phase3_minutes(v) AS (
    CASE WHEN isfinite(TRY_CAST(v AS DOUBLE)) THEN TRY_CAST(v AS DOUBLE) END
);

CREATE OR REPLACE TEMP MACRO phase3_bool(v) AS (
    CASE lower(phase3_trim(v)) WHEN 'true' THEN true WHEN 'false' THEN false END
);

CREATE OR REPLACE TEMP MACRO phase3_date(v) AS (
    CASE WHEN regexp_full_match(v, '[0-9]{4}-[0-9]{2}-[0-9]{2}') THEN TRY_CAST(v AS DATE) END
);

CREATE OR REPLACE TEMP MACRO phase3_ist(v) AS (
    CASE
        WHEN regexp_full_match(v, '[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}([.][0-9]{1,6})?Z')
            THEN timezone('Asia/Kolkata', TRY_CAST(v AS TIMESTAMPTZ))
        WHEN regexp_full_match(v, '[0-9]{4}-[0-9]{2}-[0-9]{2}[ T][0-9]{2}:[0-9]{2}:[0-9]{2}([.][0-9]{1,6})?')
            THEN TRY_CAST(v AS TIMESTAMP)
    END
);

CREATE OR REPLACE TEMP MACRO phase3_first_week() AS DATE '2026-08-03';
CREATE OR REPLACE TEMP MACRO phase3_launch() AS TIMESTAMP '2026-09-28 00:00:00';
CREATE OR REPLACE TEMP MACRO phase3_night(ts) AS (CAST(ts AS TIME) < TIME '04:00:00');
CREATE OR REPLACE TEMP MACRO phase3_post_launch(ts) AS (ts >= phase3_launch());

CREATE OR REPLACE TABLE clean.normalized_transactions AS
SELECT order_id, status, customer_id, store_id, rider_id, source_system,
    phase3_city(city) AS city, phase3_ist(created_at) AS created_at_ist,
    phase3_money(gmv) AS gmv, phase3_money(discount) AS discount,
    phase3_money(delivery_fee) AS delivery_fee, phase3_trim(promo_code) AS promo_code,
    phase3_minutes(promised_minutes) AS promised_minutes,
    phase3_minutes(delivered_minutes) AS delivered_minutes, phase3_bool(is_test) AS is_test,
    city AS raw_city, created_at AS raw_created_at, gmv AS raw_gmv, discount AS raw_discount,
    delivery_fee AS raw_delivery_fee, promo_code AS raw_promo_code,
    promised_minutes AS raw_promised_minutes, delivered_minutes AS raw_delivered_minutes,
    is_test AS raw_is_test
FROM raw.orders;

CREATE OR REPLACE TABLE clean.customers AS
SELECT customer_id, phase3_city(city) AS city, phase3_date(signup_date) AS signup_date, city AS raw_city
FROM raw.customers;

CREATE OR REPLACE TABLE clean.stores AS
SELECT store_id, phase3_city(city) AS city, phase3_bool(night_enabled) AS night_enabled, city AS raw_city
FROM raw.stores;

CREATE OR REPLACE TABLE clean.riders AS
SELECT rider_id, phase3_city(city) AS city, city AS raw_city FROM raw.riders;

CREATE OR REPLACE TABLE clean.experiment_assignment AS
SELECT customer_id, experiment_group, phase3_date(assigned_at) AS assigned_at FROM raw.experiment_assignment;

CREATE OR REPLACE TABLE clean.rider_costs AS
SELECT CASE WHEN regexp_full_match(hour, '[0-9]+') THEN TRY_CAST(hour AS TINYINT) END AS hour,
    phase3_money(rider_cost_per_order) AS rider_cost_per_order
FROM raw.rider_costs;

CREATE OR REPLACE TEMP TABLE phase3_unmapped_cities AS
SELECT 'orders' AS source_table, raw_city FROM clean.normalized_transactions WHERE city IS NULL
UNION ALL SELECT 'customers', raw_city FROM clean.customers WHERE city IS NULL
UNION ALL SELECT 'stores', raw_city FROM clean.stores WHERE city IS NULL
UNION ALL SELECT 'riders', raw_city FROM clean.riders WHERE city IS NULL;

CREATE OR REPLACE TEMP TABLE phase3_input_checks AS
SELECT 'Missing or invalid order timestamp' AS check_name,
    count(*) FILTER (WHERE created_at_ist IS NULL) AS violations
FROM clean.normalized_transactions
UNION ALL
SELECT 'Missing or invalid monetary values', count(*) FILTER (
    WHERE gmv IS NULL OR discount IS NULL OR delivery_fee IS NULL
) FROM clean.normalized_transactions
UNION ALL
SELECT 'Missing or invalid minutes', count(*) FILTER (
    WHERE promised_minutes IS NULL OR promised_minutes <= 0 OR delivered_minutes < 0
        OR (delivered_minutes IS NULL AND phase3_trim(raw_delivered_minutes) IS NOT NULL)
        OR (status = 'DELIVERED' AND (delivered_minutes IS NULL OR delivered_minutes <= 0))
) FROM clean.normalized_transactions
UNION ALL
SELECT 'Missing or invalid order status, test flag, source or identity', count(*) FILTER (
    WHERE is_test IS NULL OR status IS NULL OR status NOT IN ('DELIVERED', 'REFUNDED', 'CANCELLED')
        OR source_system IS NULL OR source_system NOT IN ('app', 'legacy_pos')
        OR phase3_trim(order_id) IS NULL OR phase3_trim(customer_id) IS NULL
        OR phase3_trim(store_id) IS NULL OR phase3_trim(rider_id) IS NULL
) FROM clean.normalized_transactions
UNION ALL
SELECT 'Unmapped city values', count(*) FROM phase3_unmapped_cities
UNION ALL
SELECT 'Invalid customer keys or signup dates',
    count(*) - count(DISTINCT customer_id) FILTER (
        WHERE phase3_trim(customer_id) IS NOT NULL AND signup_date IS NOT NULL
    ) FROM clean.customers
UNION ALL
SELECT 'Invalid store keys or night flags',
    count(*) - count(DISTINCT store_id) FILTER (
        WHERE phase3_trim(store_id) IS NOT NULL AND night_enabled IS NOT NULL
    ) FROM clean.stores
UNION ALL
SELECT 'Invalid rider keys',
    count(*) - count(DISTINCT rider_id) FILTER (WHERE phase3_trim(rider_id) IS NOT NULL)
FROM clean.riders
UNION ALL
SELECT 'Invalid assignment keys, dates or groups',
    count(*) - count(DISTINCT customer_id) FILTER (
        WHERE phase3_trim(customer_id) IS NOT NULL AND assigned_at IS NOT NULL
            AND experiment_group IN ('free_delivery', 'control')
    ) FROM clean.experiment_assignment
UNION ALL
SELECT 'Invalid, missing or duplicate hourly rider costs',
    count(*) + 24 - 2 * count(DISTINCT hour) FILTER (
        WHERE hour BETWEEN 0 AND 23 AND rider_cost_per_order >= 0
    ) FROM clean.rider_costs;

SELECT CASE WHEN count(*) > 0 THEN error(
    'Normalization failed: ' || string_agg(check_name || ' (' || violations || ')', ', ' ORDER BY check_name)
    || coalesce((
        SELECT '. Unmapped cities: ' || string_agg(source_table || '=' || city_label, ', ' ORDER BY source_table, city_label)
        FROM (
            SELECT DISTINCT source_table, coalesce(to_json(raw_city)::VARCHAR, 'NULL') AS city_label
            FROM phase3_unmapped_cities ORDER BY source_table, city_label LIMIT 20
        )
    ), '')
) END
FROM phase3_input_checks WHERE violations > 0;

-- Verify normalized payloads before allowing the transaction identity to collapse records.
CREATE OR REPLACE TEMP TABLE phase3_conflicting_identities AS
SELECT order_id, status
FROM (
    SELECT DISTINCT order_id, status, customer_id, store_id, rider_id, city, created_at_ist,
        gmv, discount, delivery_fee, promo_code, promised_minutes, delivered_minutes, is_test
    FROM clean.normalized_transactions
)
GROUP BY order_id, status HAVING count(*) > 1;

SELECT CASE WHEN count(*) > 0 THEN error(
    'Conflicting normalized records for ' || count(*) || ' order ID and status pairs. Examples: ' ||
    (SELECT string_agg(order_id || ' / ' || status, ', ' ORDER BY order_id, status)
     FROM (SELECT * FROM phase3_conflicting_identities ORDER BY order_id, status LIMIT 10))
) END
FROM phase3_conflicting_identities;

CREATE OR REPLACE TEMP TABLE phase3_deduplicated AS
SELECT *
FROM clean.normalized_transactions
QUALIFY row_number() OVER (
    PARTITION BY order_id, status
    ORDER BY source_system, raw_created_at, raw_city, raw_gmv, raw_discount, raw_delivery_fee,
        raw_promo_code, raw_promised_minutes, raw_delivered_minutes, raw_is_test
) = 1;

CREATE OR REPLACE TEMP VIEW phase3_deliveries AS
SELECT * FROM phase3_deduplicated WHERE status = 'DELIVERED' AND NOT is_test;

CREATE OR REPLACE TEMP VIEW phase3_cancelled AS
SELECT * FROM phase3_deduplicated WHERE status = 'CANCELLED' AND NOT is_test;

CREATE OR REPLACE TEMP TABLE phase3_refund_linkage AS
WITH refunds AS (
    SELECT *, regexp_replace(order_id, '-R$', '') AS original_order_id
    FROM phase3_deduplicated WHERE status = 'REFUNDED'
)
SELECT r.*, count(d.order_id) OVER (PARTITION BY r.order_id) AS delivery_matches,
    r.is_test OR coalesce(d.is_test, false) AS excluded_as_test,
    d.gmv AS delivery_gmv,
    r.customer_id IS NOT DISTINCT FROM d.customer_id AND r.store_id IS NOT DISTINCT FROM d.store_id
        AND r.rider_id IS NOT DISTINCT FROM d.rider_id AND r.city IS NOT DISTINCT FROM d.city AS identity_matches
FROM refunds r
LEFT JOIN phase3_deduplicated d ON d.order_id = r.original_order_id AND d.status = 'DELIVERED';

CREATE OR REPLACE TABLE clean.refunds AS
SELECT order_id, original_order_id, customer_id, store_id, rider_id, city, status,
    created_at_ist, raw_created_at, raw_city, source_system, gmv,
    abs(gmv)::DECIMAL(18, 2) AS refund_amount
FROM phase3_refund_linkage WHERE NOT excluded_as_test;

CREATE OR REPLACE TEMP VIEW phase3_refund_totals AS
SELECT original_order_id, sum(refund_amount) AS refund_amount
FROM clean.refunds GROUP BY original_order_id;

CREATE OR REPLACE TABLE clean.orders AS
WITH enriched AS (
    SELECT d.order_id, d.customer_id, d.store_id, d.rider_id, d.city, d.status, d.created_at_ist,
        d.raw_created_at, d.raw_city, d.source_system, d.is_test, d.gmv, d.discount,
        d.delivery_fee, d.promo_code, d.promised_minutes, d.delivered_minutes,
        d.created_at_ist::DATE AS order_date, hour(d.created_at_ist)::TINYINT AS order_hour,
        date_trunc('week', d.created_at_ist)::DATE AS week_start,
        phase3_night(d.created_at_ist) AS is_night, phase3_post_launch(d.created_at_ist) AS is_post_launch,
        d.delivered_minutes <= d.promised_minutes AS is_on_time,
        coalesce(f.refund_amount, 0)::DECIMAL(18, 2) AS refund_amount,
        f.original_order_id IS NOT NULL AS is_refunded,
        c.signup_date AS customer_signup_date, a.experiment_group, a.assigned_at AS experiment_assigned_at,
        s.night_enabled
    FROM phase3_deliveries d
    LEFT JOIN clean.customers c USING (customer_id)
    LEFT JOIN clean.stores s USING (store_id)
    LEFT JOIN clean.experiment_assignment a USING (customer_id)
    LEFT JOIN phase3_refund_totals f ON d.order_id = f.original_order_id
)
SELECT *, (date_diff('week', phase3_first_week(), week_start) + 1)::INTEGER AS week_number,
    CASE WHEN is_post_launch THEN (date_diff('week', phase3_launch()::DATE, week_start) + 1)::INTEGER END
        AS post_launch_week,
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS time_band,
    (gmv - refund_amount)::DECIMAL(18, 2) AS net_gmv
FROM enriched;
