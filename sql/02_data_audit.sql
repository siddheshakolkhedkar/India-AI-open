-- Session-local diagnostics. Run against a read-only connection.
SET TimeZone = 'UTC';

CREATE TEMP MACRO blank(v) AS (v IS NULL OR regexp_full_match(v, '[[:space:]]*'));
CREATE TEMP MACRO money(v) AS TRY_CAST(v AS DECIMAL(20, 4));
CREATE TEMP MACRO minutes(v) AS (
    CASE WHEN isfinite(TRY_CAST(v AS DOUBLE)) THEN TRY_CAST(v AS DOUBLE) END
);
CREATE TEMP MACRO boolean_value(v) AS (
    CASE lower(trim(v)) WHEN 'true' THEN true WHEN 'false' THEN false END
);
CREATE TEMP MACRO local_date(v) AS (
    CASE WHEN regexp_full_match(v, '[0-9]{4}-[0-9]{2}-[0-9]{2}')
        THEN TRY_CAST(v AS DATE) END
);
CREATE TEMP MACRO launch() AS TIMESTAMP '2026-09-28 00:00:00';
CREATE TEMP MACRO night(ts) AS (CAST(ts AS TIME) < TIME '04:00:00');
CREATE TEMP MACRO city_name(v) AS (
    CASE lower(regexp_replace(v, '^[[:space:]]+|[[:space:]]+$', '', 'g'))
        WHEN 'bengaluru' THEN 'Bengaluru' WHEN 'bangalore' THEN 'Bengaluru' WHEN 'blr' THEN 'Bengaluru'
        WHEN 'mumbai' THEN 'Mumbai' WHEN 'bombay' THEN 'Mumbai'
        WHEN 'gurugram' THEN 'Gurugram' WHEN 'gurgaon' THEN 'Gurugram'
        WHEN 'hyderabad' THEN 'Hyderabad' WHEN 'hyd' THEN 'Hyderabad'
    END
);

CREATE TEMP TABLE audit_results (
    section VARCHAR, metric VARCHAR, scope VARCHAR, segment VARCHAR,
    unit VARCHAR, value VARCHAR, denominator BIGINT
);

CREATE TEMP TABLE order_rows AS
WITH formats AS (
    SELECT *,
        CASE
            WHEN blank(created_at) THEN 'missing'
            WHEN regexp_full_match(created_at, '[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z')
                THEN 'UTC Z'
            WHEN regexp_full_match(created_at, '[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}')
                THEN 'IST local'
            ELSE 'unsupported'
        END AS ts_format
    FROM raw.orders
), parsed AS (
    SELECT *,
        CASE WHEN ts_format = 'UTC Z' THEN TRY_CAST(created_at AS TIMESTAMPTZ)::TIMESTAMP
             WHEN ts_format = 'IST local' THEN TRY_CAST(created_at AS TIMESTAMP)
        END AS clock_ts
    FROM formats
)
SELECT *, clock_ts + CASE WHEN ts_format = 'UTC Z' THEN INTERVAL '330 minutes'
                         ELSE INTERVAL '0 minutes' END AS ist_ts,
    city_name(city) AS canonical_city, money(gmv) AS gmv_value, money(discount) AS discount_value,
    money(delivery_fee) AS fee_value, minutes(promised_minutes) AS promised_value,
    minutes(delivered_minutes) AS delivered_value, boolean_value(is_test) AS test_flag
FROM parsed;

-- First compare rows within a source, then across app and legacy_pos when their
-- timestamp encodings agree with the observed source patterns.
CREATE TEMP TABLE order_equivalence AS
WITH source_keys AS (
    SELECT *, CASE WHEN ist_ts IS NOT NULL AND (
        (source_system = 'app' AND ts_format = 'IST local')
        OR (source_system = 'legacy_pos' AND ts_format = 'UTC Z')
    ) THEN NULL ELSE source_system END AS comparison_source
    FROM order_rows
)
SELECT *, count(*) OVER cross_source AS normalized_copies,
    row_number() OVER (cross_source ORDER BY source_system, city, created_at) AS copy_number,
    count(*) OVER same_source AS same_source_copies,
    row_number() OVER (same_source ORDER BY city, created_at) AS same_source_copy_number
FROM source_keys
WINDOW cross_source AS (
    PARTITION BY order_id, customer_id, store_id, rider_id, coalesce(canonical_city, city),
        ist_ts, CASE WHEN ist_ts IS NULL THEN created_at END, comparison_source, status, gmv,
        discount, delivery_fee, promo_code, promised_minutes, delivered_minutes, is_test
), same_source AS (
    PARTITION BY order_id, customer_id, store_id, rider_id, coalesce(canonical_city, city),
        ist_ts, CASE WHEN ist_ts IS NULL THEN created_at END, source_system, status, gmv,
        discount, delivery_fee, promo_code, promised_minutes, delivered_minutes, is_test
);

CREATE TEMP VIEW diagnostic_orders AS
SELECT * FROM order_equivalence WHERE copy_number = 1;

CREATE TEMP VIEW audit_orders AS
SELECT 'raw' AS scope, * FROM order_equivalence
UNION ALL
SELECT 'diagnostically deduplicated', * FROM diagnostic_orders;

CREATE TEMP TABLE exact_order_groups AS
SELECT *, count(*) AS copies FROM raw.orders GROUP BY ALL;

CREATE TEMP VIEW customer_reference AS
SELECT customer_id, count(*) AS key_rows,
    CASE WHEN count(DISTINCT [city_name(city)]) = 1 THEN min(city_name(city)) END AS city,
    CASE WHEN count(DISTINCT [local_date(signup_date)]) = 1 THEN min(local_date(signup_date)) END AS signup
FROM raw.customers WHERE NOT blank(customer_id) GROUP BY customer_id;

CREATE TEMP VIEW store_reference AS
SELECT store_id, count(*) AS key_rows,
    CASE WHEN count(DISTINCT [city_name(city)]) = 1 THEN min(city_name(city)) END AS city,
    CASE WHEN count(DISTINCT [boolean_value(night_enabled)]) = 1
         THEN any_value(boolean_value(night_enabled)) END AS night_enabled
FROM raw.stores WHERE NOT blank(store_id) GROUP BY store_id;

CREATE TEMP VIEW rider_reference AS
SELECT rider_id, count(*) AS key_rows,
    CASE WHEN count(DISTINCT [city_name(city)]) = 1 THEN min(city_name(city)) END AS city
FROM raw.riders WHERE NOT blank(rider_id) GROUP BY rider_id;

CREATE TEMP VIEW assignment_reference AS
SELECT customer_id, count(*) AS key_rows,
    count(DISTINCT [experiment_group]) AS group_values,
    count(DISTINCT [assigned_at]) AS date_values,
    CASE WHEN count(DISTINCT [experiment_group]) = 1 THEN min(experiment_group) END AS experiment_group,
    CASE WHEN count(DISTINCT [local_date(assigned_at)]) = 1 THEN min(local_date(assigned_at)) END AS assigned_date
FROM raw.experiment_assignment WHERE NOT blank(customer_id) GROUP BY customer_id;

CREATE TEMP TABLE order_context AS
SELECT o.*, c.city AS customer_city, s.city AS store_city, r.city AS rider_city,
    c.signup, s.night_enabled, a.experiment_group, a.assigned_date,
    c.key_rows AS customer_key_rows, s.key_rows AS store_key_rows, r.key_rows AS rider_key_rows,
    a.key_rows AS assignment_key_rows
FROM audit_orders o
LEFT JOIN customer_reference c USING (customer_id)
LEFT JOIN store_reference s USING (store_id)
LEFT JOIN rider_reference r USING (rider_id)
LEFT JOIN assignment_reference a USING (customer_id);

-- Count key repetitions, with the first row of each group excluded from excess counts.
CREATE TEMP TABLE repeated_ids AS
SELECT scope, order_id, count(*) AS copies,
    count(DISTINCT [status]) AS statuses,
    count_if(status = 'DELIVERED') AS deliveries,
    count_if(status = 'REFUNDED') AS refunds,
    count_if(status = 'CANCELLED') AS cancellations,
    count(DISTINCT [customer_id, store_id, rider_id, coalesce(canonical_city, city)]) AS identities
FROM audit_orders WHERE NOT blank(order_id) GROUP BY scope, order_id;

CREATE TEMP TABLE repeated_status AS
SELECT scope, order_id, status, count(*) AS copies,
    count(DISTINCT [customer_id, store_id, rider_id, coalesce(canonical_city, city)]) AS identities,
    count(DISTINCT [gmv_value, discount_value, fee_value]) AS amounts,
    count(DISTINCT struct_pack(ts := ist_ts, raw_ts := CASE WHEN ist_ts IS NULL THEN created_at END)) AS times
FROM audit_orders WHERE NOT blank(order_id) GROUP BY scope, order_id, status;

-- Profile source columns only. Cast JSON fields to text for missingness checks.
CREATE TEMP MACRO profile_rows(source_table, table_label) AS TABLE (
    WITH cells AS (
        SELECT column_name, cell
        FROM (SELECT COLUMNS(*)::VARCHAR FROM query_table(source_table))
        UNPIVOT INCLUDE NULLS (cell FOR column_name IN (COLUMNS(*)))
    )
    SELECT 'Profiling' AS section, m.metric, 'raw' AS scope,
        table_label || '.' || column_name AS segment, 'rows' AS unit,
        m.value::VARCHAR AS value, totals.n AS denominator
    FROM (
        SELECT column_name, count(*) AS n, count_if(cell IS NULL) AS null_values,
            count_if(cell = '') AS empty_values,
            count_if(cell <> '' AND blank(cell)) AS whitespace_only_values
        FROM cells GROUP BY column_name
    ) totals
    CROSS JOIN LATERAL (VALUES
        ('null values', totals.null_values), ('empty values', totals.empty_values),
        ('whitespace-only values', totals.whitespace_only_values)
    ) m(metric, value)
);

INSERT INTO audit_results
SELECT * FROM profile_rows('raw.orders', 'orders')
UNION ALL
SELECT * FROM profile_rows('raw.customers', 'customers')
UNION ALL
SELECT * FROM profile_rows('raw.stores', 'stores')
UNION ALL
SELECT * FROM profile_rows('raw.riders', 'riders')
UNION ALL
SELECT * FROM profile_rows('raw.experiment_assignment', 'experiment_assignment')
UNION ALL
SELECT * FROM profile_rows('raw.rider_costs', 'rider_costs')
UNION ALL
SELECT * FROM profile_rows('raw.cost_sheet', 'cost_sheet');

INSERT INTO audit_results
SELECT 'Profiling', 'row count', 'raw', 'orders', 'rows', count(*), NULL FROM raw.orders
UNION ALL
SELECT 'Profiling', 'distinct keys', 'raw', 'orders.order_id', 'keys',
    count(DISTINCT order_id) FILTER (WHERE NOT blank(order_id)), NULL FROM raw.orders
UNION ALL
SELECT 'Profiling', 'row count', 'raw', 'customers', 'rows', count(*), NULL FROM raw.customers
UNION ALL
SELECT 'Profiling', 'distinct keys', 'raw', 'customers.customer_id', 'keys',
    count(DISTINCT customer_id) FILTER (WHERE NOT blank(customer_id)), NULL FROM raw.customers
UNION ALL
SELECT 'Profiling', 'row count', 'raw', 'stores', 'rows', count(*), NULL FROM raw.stores
UNION ALL
SELECT 'Profiling', 'distinct keys', 'raw', 'stores.store_id', 'keys',
    count(DISTINCT store_id) FILTER (WHERE NOT blank(store_id)), NULL FROM raw.stores
UNION ALL
SELECT 'Profiling', 'row count', 'raw', 'riders', 'rows', count(*), NULL FROM raw.riders
UNION ALL
SELECT 'Profiling', 'distinct keys', 'raw', 'riders.rider_id', 'keys',
    count(DISTINCT rider_id) FILTER (WHERE NOT blank(rider_id)), NULL FROM raw.riders
UNION ALL
SELECT 'Profiling', 'row count', 'raw', 'experiment_assignment', 'rows', count(*), NULL FROM raw.experiment_assignment
UNION ALL
SELECT 'Profiling', 'distinct keys', 'raw', 'experiment_assignment.customer_id', 'keys',
    count(DISTINCT customer_id) FILTER (WHERE NOT blank(customer_id)), NULL FROM raw.experiment_assignment
UNION ALL
SELECT 'Profiling', 'row count', 'raw', 'rider_costs', 'rows', count(*), NULL FROM raw.rider_costs
UNION ALL
SELECT 'Profiling', 'distinct keys', 'raw', 'rider_costs.hour', 'keys',
    count(DISTINCT hour) FILTER (WHERE NOT blank(hour)), NULL FROM raw.rider_costs
UNION ALL
SELECT 'Profiling', 'row count', 'raw', 'cost_sheet', 'rows', count(*), NULL FROM raw.cost_sheet;

CREATE TEMP MACRO invalid_cell(v, parsed) AS (NOT blank(v) AND parsed IS NULL);
INSERT INTO audit_results
SELECT 'Profiling', 'invalid type', 'raw', 'orders.' || column_name, 'rows', value, n
FROM (UNPIVOT (
    SELECT count(*) AS n,
        count_if(invalid_cell(gmv::VARCHAR, gmv_value)) AS gmv,
        count_if(invalid_cell(discount::VARCHAR, discount_value)) AS discount,
        count_if(invalid_cell(delivery_fee::VARCHAR, fee_value)) AS delivery_fee,
        count_if(invalid_cell(promised_minutes::VARCHAR, promised_value)) AS promised_minutes,
        count_if(invalid_cell(delivered_minutes::VARCHAR, delivered_value)) AS delivered_minutes,
        count_if(invalid_cell(is_test::VARCHAR, test_flag)) AS is_test,
        count_if(invalid_cell(created_at::VARCHAR, ist_ts)) AS created_at
    FROM order_rows
) ON COLUMNS(* EXCLUDE n) INTO NAME column_name VALUE value)
UNION ALL
SELECT 'Profiling', 'invalid type', 'raw', 'customers.' || column_name, 'rows', value, n
FROM (UNPIVOT (
    SELECT count(*) AS n,
        count_if(invalid_cell(signup_date::VARCHAR, local_date(signup_date))) AS signup_date
    FROM raw.customers
) ON COLUMNS(* EXCLUDE n) INTO NAME column_name VALUE value)
UNION ALL
SELECT 'Profiling', 'invalid type', 'raw', 'stores.' || column_name, 'rows', value, n
FROM (UNPIVOT (
    SELECT count(*) AS n,
        count_if(invalid_cell(night_enabled::VARCHAR, boolean_value(night_enabled))) AS night_enabled
    FROM raw.stores
) ON COLUMNS(* EXCLUDE n) INTO NAME column_name VALUE value)
UNION ALL
SELECT 'Profiling', 'invalid type', 'raw', 'experiment_assignment.' || column_name, 'rows', value, n
FROM (UNPIVOT (
    SELECT count(*) AS n,
        count_if(invalid_cell(assigned_at::VARCHAR, local_date(assigned_at))) AS assigned_at
    FROM raw.experiment_assignment
) ON COLUMNS(* EXCLUDE n) INTO NAME column_name VALUE value)
UNION ALL
SELECT 'Profiling', 'invalid type', 'raw', 'rider_costs.' || column_name, 'rows', value, n
FROM (UNPIVOT (
    SELECT count(*) AS n,
        count_if(invalid_cell(hour::VARCHAR, CASE WHEN regexp_full_match(hour, '[0-9]+') THEN TRY_CAST(hour AS INTEGER) END)) AS hour,
        count_if(invalid_cell(rider_cost_per_order::VARCHAR, money(rider_cost_per_order))) AS rider_cost_per_order
    FROM raw.rider_costs
) ON COLUMNS(* EXCLUDE n) INTO NAME column_name VALUE value)
UNION ALL
SELECT 'Profiling', 'invalid type', 'raw', 'cost_sheet.' || column_name, 'rows', value, n
FROM (UNPIVOT (
    SELECT count(*) AS n,
        count_if(invalid_cell(gross_margin_on_goods::VARCHAR, minutes(gross_margin_on_goods::VARCHAR))) AS gross_margin_on_goods,
        count_if(invalid_cell(packaging_cost_per_order::VARCHAR, money(packaging_cost_per_order::VARCHAR))) AS packaging_cost_per_order,
        count_if(invalid_cell(night_store_cost_per_store_per_night_inr::VARCHAR, money(night_store_cost_per_store_per_night_inr::VARCHAR))) AS night_store_cost_per_store_per_night_inr
    FROM raw.cost_sheet
) ON COLUMNS(* EXCLUDE n) INTO NAME column_name VALUE value);

INSERT INTO audit_results
SELECT 'Profiling', 'unexpected category', 'raw', field, 'rows', affected, n
FROM (UNPIVOT (
    SELECT count(*) AS n,
        count_if(status IS NULL OR status NOT IN ('DELIVERED', 'CANCELLED', 'REFUNDED')) AS "orders.status",
        count_if(source_system IS NULL OR source_system NOT IN ('app', 'legacy_pos')) AS "orders.source_system"
    FROM order_rows
) ON COLUMNS(* EXCLUDE n) INTO NAME field VALUE affected)
UNION ALL
SELECT 'Profiling', 'unexpected category', 'raw', 'experiment_assignment.experiment_group', 'rows',
    count_if(experiment_group IS NULL OR experiment_group NOT IN ('free_delivery', 'control')), count(*)
FROM raw.experiment_assignment
UNION ALL
SELECT 'Profiling', 'observed promo code', 'raw', coalesce(to_json(promo_code)::VARCHAR, 'null'), 'rows', count(*),
    (SELECT count(*) FROM order_rows)
FROM order_rows GROUP BY promo_code;

-- Group sizes and row-level overlap are separate metrics.
INSERT INTO audit_results
WITH sizes AS (
    SELECT 'exact duplicate rows' AS metric, copies FROM exact_order_groups
    UNION ALL
    SELECT 'city and IST equivalent rows within source', same_source_copies
    FROM order_equivalence WHERE same_source_copy_number = 1
    UNION ALL
    SELECT 'city and IST equivalent rows across sources', normalized_copies FROM diagnostic_orders
    UNION ALL
    SELECT 'repeated order IDs', copies FROM repeated_ids WHERE scope = 'raw'
    UNION ALL
    SELECT 'repeated order ID and status', copies FROM repeated_status WHERE scope = 'raw'
)
SELECT 'Duplicates', metric, 'raw', 'orders', m.unit, m.value,
    CASE WHEN m.unit = 'groups' THEN total_groups ELSE (SELECT count(*) FROM order_rows) END
FROM (
    SELECT metric, count(*) AS total_groups, count_if(copies > 1) AS groups,
        coalesce(sum(copies) FILTER (WHERE copies > 1), 0) AS group_rows,
        sum(copies - 1) AS excess
    FROM sizes GROUP BY metric
) s CROSS JOIN LATERAL (VALUES
    ('groups', s.groups), ('rows in groups', s.group_rows), ('excess rows', s.excess)
) m(unit, value);

CREATE TEMP MACRO exact_profile(source_table) AS TABLE (
    WITH sizes AS (
        SELECT *, count(*) AS copies FROM query_table(source_table) GROUP BY ALL
    ), totals AS (
        SELECT count(*) AS n_groups, coalesce(sum(copies), 0) AS n_rows,
            count_if(copies > 1) AS repeated, coalesce(sum(copies - 1), 0) AS excess,
            coalesce(sum(copies) FILTER (WHERE copies > 1), 0) AS group_rows
        FROM sizes
    )
    SELECT 'Duplicates' AS section, 'exact duplicate rows' AS metric, 'raw' AS scope,
        source_table AS segment, m.unit, m.value, m.denominator
    FROM totals t CROSS JOIN LATERAL (VALUES
        ('groups', t.repeated, t.n_groups), ('rows in groups', t.group_rows, t.n_rows),
        ('excess rows', t.excess, t.n_rows)
    ) m(unit, value, denominator)
);

INSERT INTO audit_results
SELECT * FROM exact_profile('raw.customers')
UNION ALL SELECT * FROM exact_profile('raw.stores')
UNION ALL SELECT * FROM exact_profile('raw.riders')
UNION ALL SELECT * FROM exact_profile('raw.experiment_assignment')
UNION ALL SELECT * FROM exact_profile('raw.rider_costs')
UNION ALL SELECT * FROM exact_profile('raw.cost_sheet');

INSERT INTO audit_results
SELECT 'Duplicates', 'order ID review', scope, metric, 'order IDs', affected, n
FROM (UNPIVOT (
    SELECT scope, count(*) AS n,
        count_if(copies > 1 AND statuses > 1) AS "mixed-status IDs",
        count_if(deliveries > 0 AND refunds > 0) AS "delivery and refund IDs",
        count_if(deliveries = 1 AND refunds = 1 AND cancellations = 0 AND copies = 2
            AND identities = 1) AS "one delivery and one refund with matching identity",
        count_if(deliveries > 0 AND refunds > 0 AND identities > 1) AS "delivery and refund identity conflicts",
        count_if(copies > 1 AND identities > 1) AS "repeated IDs with conflicting identity"
    FROM repeated_ids GROUP BY scope
) ON COLUMNS(* EXCLUDE (scope, n)) INTO NAME metric VALUE affected)
UNION ALL
SELECT 'Duplicates', 'same-status key review', scope, coalesce(status, '(NULL)') || ' / ' || metric,
    'order ID and status groups', affected, n
FROM (UNPIVOT (
    SELECT scope, status, count(*) AS n, count_if(copies > 1) AS "repeated groups",
        count_if(copies > 1 AND identities > 1) AS "identity conflicts",
        count_if(copies > 1 AND amounts > 1) AS "amount conflicts",
        count_if(copies > 1 AND times > 1) AS "IST timestamp conflicts"
    FROM repeated_status GROUP BY scope, status
) ON COLUMNS(* EXCLUDE (scope, status, n)) INTO NAME metric VALUE affected);

CREATE TEMP TABLE differing_fields AS
WITH comparisons AS (
    SELECT order_id, status, grouping(status) AS across_statuses, count(*) AS copies,
        count(DISTINCT [customer_id]) AS "customer_id_values",
        count(DISTINCT [store_id]) AS "store_id_values",
        count(DISTINCT [rider_id]) AS "rider_id_values",
        count(DISTINCT [city]) AS "city_values",
        count(DISTINCT [created_at]) AS "created_at_values",
        count(DISTINCT [source_system]) AS "source_system_values",
        count(DISTINCT [status]) AS "status_values",
        count(DISTINCT [gmv]) AS "gmv_values",
        count(DISTINCT [discount]) AS "discount_values",
        count(DISTINCT [delivery_fee]) AS "delivery_fee_values",
        count(DISTINCT [promo_code]) AS "promo_code_values",
        count(DISTINCT [promised_minutes]) AS "promised_minutes_values",
        count(DISTINCT [delivered_minutes]) AS "delivered_minutes_values",
        count(DISTINCT [is_test]) AS "is_test_values",
        count(DISTINCT [canonical_city]) AS "canonical_city_values",
        count(DISTINCT [ist_ts]) AS "ist_ts_values"
    FROM order_rows WHERE NOT blank(order_id)
    GROUP BY GROUPING SETS ((order_id), (order_id, status)) HAVING count(*) > 1
)
SELECT order_id, status, across_statuses, copies, replace(column_name, '_values', '') AS column_name, values_seen
FROM (UNPIVOT comparisons ON COLUMNS('.*_values$') INTO NAME column_name VALUE values_seen);

INSERT INTO audit_results
SELECT 'Duplicates', 'fields differing in repeated records', 'raw',
    CASE WHEN across_statuses = 1 THEN 'all statuses' ELSE coalesce(status, '(NULL)') END || ' / ' || column_name,
    'groups', count_if(values_seen > 1), count(*)
FROM differing_fields GROUP BY across_statuses, status, column_name;

CREATE TEMP TABLE order_checks AS
SELECT scope, status,
    canonical_city IS NOT NULL AND canonical_city <> city AS check_0_0,
    canonical_city IS NULL AS check_0_1,
    canonical_city IS NOT NULL AND store_city IS NOT NULL AND canonical_city <> store_city AS check_0_2,
    canonical_city IS NULL OR store_city IS NULL AS check_0_3,
    canonical_city IS NOT NULL AND rider_city IS NOT NULL AND canonical_city <> rider_city AS check_0_4,
    canonical_city IS NULL OR rider_city IS NULL AS check_0_5,
    canonical_city IS NOT NULL AND customer_city IS NOT NULL AND canonical_city <> customer_city AS check_0_6,
    canonical_city IS NULL OR customer_city IS NULL AS check_0_7,
    ts_format = 'UTC Z' AS check_1_0,
    ts_format = 'IST local' AS check_1_1,
    ts_format = 'missing' AS check_1_2,
    NOT blank(created_at) AND ist_ts IS NULL AS check_1_3,
    (source_system = 'legacy_pos' AND ts_format <> 'UTC Z') OR (source_system = 'app' AND ts_format <> 'IST local') AS check_1_4,
    ts_format = 'UTC Z' AND clock_ts::DATE <> ist_ts::DATE AS check_1_5,
    ts_format = 'UTC Z' AND night(clock_ts) <> night(ist_ts) AS check_1_6,
    ts_format = 'UTC Z' AND (clock_ts >= launch()) <> (ist_ts >= launch()) AS check_1_7,
    night(ist_ts) AND ist_ts < launch() AS check_1_8,
    night(ist_ts) AND ist_ts < launch() AND status = 'DELIVERED' AND test_flag = false AS check_1_9,
    true AS check_2_0,
    test_flag = true AS check_2_1,
    test_flag = false AS check_2_2,
    test_flag IS NULL AS check_2_3,
    status = 'DELIVERED' AND gmv_value < 0 AS check_3_0,
    status = 'DELIVERED' AND gmv_value = 0 AS check_3_1,
    discount_value < 0 AS check_3_2,
    status <> 'REFUNDED' AND discount_value > gmv_value AS check_3_3,
    fee_value < 0 AS check_3_4,
    blank(promised_minutes) AS check_3_5,
    NOT blank(promised_minutes) AND (promised_value IS NULL OR promised_value <= 0) AS check_3_6,
    blank(delivered_minutes) AS check_3_7,
    NOT blank(delivered_minutes) AND (delivered_value IS NULL OR delivered_value < 0 OR (status = 'DELIVERED' AND delivered_value = 0)) AS check_3_8,
    ist_ts::DATE < signup AS check_3_9,
    ist_ts IS NULL OR signup IS NULL AS check_3_10,
    night(ist_ts) AND night_enabled = false AS check_3_11,
    night(ist_ts) AND ist_ts >= launch() AND night_enabled = false AS check_3_12,
    night(ist_ts) AND night_enabled IS NULL AS check_3_13,
    customer_key_rows IS NULL AS check_4_0,
    customer_key_rows > 1 AS check_4_1,
    store_key_rows IS NULL AS check_4_2,
    store_key_rows > 1 AS check_4_3,
    rider_key_rows IS NULL AS check_4_4,
    rider_key_rows > 1 AS check_4_5,
    assignment_key_rows IS NULL AS check_4_6,
    assignment_key_rows > 1 AS check_4_7,
    test_flag = true AND customer_key_rows IS NULL AS check_4_8,
    test_flag = false AND customer_key_rows IS NULL AS check_4_9,
    test_flag = true AND status <> 'REFUNDED' AND discount_value > gmv_value AS check_3_14,
    test_flag = false AND status <> 'REFUNDED' AND discount_value > gmv_value AS check_3_15
FROM order_context;

INSERT INTO audit_results
WITH rollup AS (
    SELECT scope, CASE WHEN grouping(status) = 1 THEN 'all statuses'
        ELSE coalesce(status, '(NULL)') END AS segment, count(*) AS n,
        sum(COLUMNS('^check_')::INTEGER) AS "count_\0"
    FROM order_checks GROUP BY GROUPING SETS ((scope), (scope, status))
), labels(check_id, section, metric) AS (
    VALUES
        ('count_check_0_0', 'Cities', 'order city needs standardization'),
        ('count_check_0_1', 'Cities', 'unmapped order city'),
        ('count_check_0_2', 'Cities', 'order city mismatch vs store'),
        ('count_check_0_3', 'Cities', 'city comparison unavailable vs store'),
        ('count_check_0_4', 'Cities', 'order city mismatch vs rider'),
        ('count_check_0_5', 'Cities', 'city comparison unavailable vs rider'),
        ('count_check_0_6', 'Cities', 'order city mismatch vs customer'),
        ('count_check_0_7', 'Cities', 'city comparison unavailable vs customer'),
        ('count_check_1_0', 'Timestamps', 'UTC rows'),
        ('count_check_1_1', 'Timestamps', 'IST rows'),
        ('count_check_1_2', 'Timestamps', 'missing timestamp'),
        ('count_check_1_3', 'Timestamps', 'invalid timestamp'),
        ('count_check_1_4', 'Timestamps', 'source and format mismatch'),
        ('count_check_1_5', 'Timestamps', 'UTC changes calendar date'),
        ('count_check_1_6', 'Timestamps', 'UTC changes night/day'),
        ('count_check_1_7', 'Timestamps', 'UTC changes launch classification'),
        ('count_check_1_8', 'Timestamps', 'pre-launch night records in IST'),
        ('count_check_1_9', 'Timestamps', 'pre-launch night non-test deliveries in IST'),
        ('count_check_2_0', 'Status', 'records'),
        ('count_check_2_1', 'Status', 'test records'),
        ('count_check_2_2', 'Status', 'non-test records'),
        ('count_check_2_3', 'Status', 'unknown test flag'),
        ('count_check_3_0', 'Business rules', 'negative delivered GMV'),
        ('count_check_3_1', 'Business rules', 'zero delivered GMV'),
        ('count_check_3_2', 'Business rules', 'negative discounts'),
        ('count_check_3_3', 'Business rules', 'discount exceeds non-refund GMV'),
        ('count_check_3_4', 'Business rules', 'negative delivery fees'),
        ('count_check_3_5', 'Business rules', 'missing promised minutes'),
        ('count_check_3_6', 'Business rules', 'invalid promised minutes'),
        ('count_check_3_7', 'Business rules', 'missing delivered minutes'),
        ('count_check_3_8', 'Business rules', 'invalid delivered minutes'),
        ('count_check_3_9', 'Business rules', 'orders before customer signup'),
        ('count_check_3_10', 'Business rules', 'signup comparison unavailable'),
        ('count_check_3_11', 'Business rules', 'night at non-night-enabled store'),
        ('count_check_3_12', 'Business rules', 'post-launch night at non-night-enabled store'),
        ('count_check_3_13', 'Business rules', 'night with store eligibility unknown'),
        ('count_check_4_0', 'References', 'missing customer reference'),
        ('count_check_4_1', 'References', 'non-unique customer reference'),
        ('count_check_4_2', 'References', 'missing store reference'),
        ('count_check_4_3', 'References', 'non-unique store reference'),
        ('count_check_4_4', 'References', 'missing rider reference'),
        ('count_check_4_5', 'References', 'non-unique rider reference'),
        ('count_check_4_6', 'References', 'missing assignment reference'),
        ('count_check_4_7', 'References', 'non-unique assignment reference'),
        ('count_check_4_8', 'References', 'test records with missing customer reference'),
        ('count_check_4_9', 'References', 'non-test records with missing customer reference'),
        ('count_check_3_14', 'Business rules', 'test records with discount exceeding non-refund GMV'),
        ('count_check_3_15', 'Business rules', 'non-test records with discount exceeding non-refund GMV')
)
SELECT section, metric, scope, segment, 'rows', coalesce(affected, 0), n
FROM rollup UNPIVOT INCLUDE NULLS (affected FOR check_id IN (COLUMNS('^count_')))
JOIN labels USING (check_id)
WHERE scope = 'raw' OR section IN ('Status', 'Business rules');

-- City spelling counts retain quotes so trailing spaces remain visible.
INSERT INTO audit_results
WITH cities AS (
    SELECT 'orders' AS table_name, city FROM raw.orders
    UNION ALL SELECT 'customers', city FROM raw.customers
    UNION ALL SELECT 'stores', city FROM raw.stores
    UNION ALL SELECT 'riders', city FROM raw.riders
), frequencies AS (
    SELECT table_name, city, count(*) AS n FROM cities GROUP BY ALL
)
SELECT 'Cities', 'city spelling and proposed mapping', 'raw',
    table_name || ' / ' || coalesce(to_json(city), 'null') || ' → ' || coalesce(city_name(city), '(unmapped)'),
    'rows', n, sum(n) OVER (PARTITION BY table_name)
FROM frequencies
UNION ALL
SELECT 'Cities', 'rows requiring known city standardization', 'raw', table_name, 'rows',
    count_if(city_name(city) IS NOT NULL AND city <> city_name(city)), count(*)
FROM cities GROUP BY table_name
UNION ALL
SELECT 'Cities', 'unmapped city rows', 'raw', table_name, 'rows', count_if(city_name(city) IS NULL), count(*)
FROM cities GROUP BY table_name;

INSERT INTO audit_results
WITH formats AS (
    SELECT source_system, ts_format, count(*) AS n,
        min(clock_ts) AS first_clock, max(clock_ts) AS last_clock,
        min(ist_ts) AS first_ist, max(ist_ts) AS last_ist
    FROM order_rows GROUP BY GROUPING SETS ((source_system, ts_format), ())
)
SELECT 'Timestamps', m.metric, 'raw',
    coalesce(source_system, '(all sources)') || ' / ' || coalesce(ts_format, '(all formats)'),
    m.unit, m.value, NULL
FROM formats f CROSS JOIN LATERAL (VALUES
    ('source by timestamp format', 'rows', f.n::VARCHAR),
    ('earliest source clock', 'timestamp', f.first_clock::VARCHAR),
    ('latest source clock', 'timestamp', f.last_clock::VARCHAR),
    ('earliest in IST', 'timestamp', f.first_ist::VARCHAR), ('latest in IST', 'timestamp', f.last_ist::VARCHAR)
) m(metric, unit, value);

-- Each row appears in one joint pattern per status. Flags also overlap with
-- individual checks elsewhere in the audit.
INSERT INTO audit_results
WITH patterns AS (
    SELECT status, concat_ws(' + ',
        CASE WHEN test_flag THEN 'test' END,
        CASE WHEN normalized_copies > 1 THEN 'city/time equivalent group' END,
        CASE WHEN canonical_city IS NOT NULL AND city <> canonical_city THEN 'city spelling' END,
        CASE WHEN customer_key_rows IS NULL OR store_key_rows IS NULL OR rider_key_rows IS NULL THEN 'missing dimension' END,
        CASE WHEN assignment_key_rows IS NULL THEN 'missing assignment' END,
        CASE WHEN status <> 'REFUNDED' AND discount_value > gmv_value THEN 'discount exceeds GMV' END,
        CASE WHEN ist_ts IS NULL THEN 'invalid or missing timestamp' END,
        CASE WHEN night(ist_ts) AND night_enabled = false THEN 'night at disabled store' END
    ) AS flags, count(*) AS n
    FROM order_context WHERE scope = 'raw' GROUP BY ALL
)
SELECT 'Status', 'joint flag pattern', 'raw', coalesce(status, '(NULL)') || ' / ' ||
    CASE WHEN flags = '' THEN '(none of these flags)' ELSE flags END,
    'rows', n, sum(n) OVER (PARTITION BY status)
FROM patterns;

INSERT INTO audit_results
WITH dimension_keys AS (
    SELECT 'customers' AS table_name, key_rows FROM customer_reference
    UNION ALL SELECT 'stores', key_rows FROM store_reference
    UNION ALL SELECT 'riders', key_rows FROM rider_reference
    UNION ALL SELECT 'experiment_assignment', key_rows FROM assignment_reference
), dimensions(table_name) AS (VALUES ('customers'), ('stores'), ('riders'), ('experiment_assignment'))
SELECT 'References', m.metric, 'raw', table_name, m.unit, m.value, m.denominator
FROM (
    SELECT table_name, count(key_rows) AS keys, coalesce(sum(key_rows), 0) AS rows,
        count_if(key_rows > 1) AS duplicate_keys,
        coalesce(sum(key_rows - 1) FILTER (WHERE key_rows > 1), 0) AS excess
    FROM dimensions LEFT JOIN dimension_keys USING (table_name) GROUP BY table_name
) d CROSS JOIN LATERAL (VALUES
    ('duplicate dimension keys', 'keys', d.duplicate_keys, d.keys),
    ('duplicate dimension key excess', 'excess rows', d.excess, d.rows)
) m(metric, unit, value, denominator);

CREATE TEMP VIEW hourly_costs AS
SELECT CASE WHEN regexp_full_match(hour, '[0-9]+') THEN TRY_CAST(hour AS INTEGER) END AS hour_value,
    money(rider_cost_per_order) AS cost
FROM raw.rider_costs;

INSERT INTO audit_results
WITH valid_hours AS (
    SELECT h.hour, count(c.hour_value) AS copies, count_if(c.cost IS NOT NULL) AS usable_costs
    FROM range(24) h(hour) LEFT JOIN hourly_costs c ON h.hour = c.hour_value GROUP BY h.hour
)
SELECT 'Business rules', metric, 'raw', 'rider hourly costs', unit, value, denominator
FROM (
    SELECT count_if(copies = 0) AS missing_hours, count_if(copies > 1) AS duplicate_hours,
        count_if(copies > 0 AND usable_costs = 0) AS missing_usable_cost, sum(greatest(copies - 1, 0)) AS excess
    FROM valid_hours
) h CROSS JOIN LATERAL (VALUES
    ('missing rider cost hours', 'hours', h.missing_hours, 24),
    ('duplicate rider cost hours', 'hours', h.duplicate_hours, 24),
    ('rider cost hours without a usable amount', 'hours', h.missing_usable_cost, 24),
    ('duplicate rider cost excess', 'excess rows', h.excess, (SELECT count(*) FROM hourly_costs))
) m(metric, unit, value, denominator)
UNION ALL
SELECT 'Business rules', 'invalid or out-of-range rider cost hours', 'raw', 'rider hourly costs',
    'rows', count_if(hour_value IS NULL OR hour_value NOT BETWEEN 0 AND 23), count(*) FROM hourly_costs
UNION ALL
SELECT 'Business rules', 'negative rider costs', 'raw', 'rider hourly costs',
    'rows', count_if(cost < 0), count(*) FROM hourly_costs
UNION ALL
SELECT 'Business rules', 'missing hour detail', 'raw', lpad(hour::VARCHAR, 2, '0') || ':00', 'rows', copies, NULL
FROM valid_hours WHERE copies = 0
UNION ALL
SELECT 'Business rules', 'duplicate hour detail', 'raw', lpad(hour::VARCHAR, 2, '0') || ':00', 'rows', copies, NULL
FROM valid_hours WHERE copies > 1;

-- Test exact ID linkage and the terminal -R suffix hypothesis separately.
CREATE TEMP VIEW delivery_lookup AS
SELECT scope, order_id, count(*) AS delivery_rows,
    CASE WHEN count(DISTINCT [gmv_value]) = 1 THEN min(gmv_value) END AS delivery_gmv,
    CASE WHEN count(DISTINCT [ist_ts]) = 1 THEN min(ist_ts) END AS delivery_time,
    list(DISTINCT [customer_id, store_id, rider_id, coalesce(canonical_city, city)]) AS identities
FROM audit_orders WHERE status = 'DELIVERED' AND NOT blank(order_id)
GROUP BY scope, order_id;

CREATE TEMP TABLE refund_links AS
SELECT r.*, k.method, k.link_order_id, d.delivery_rows, d.delivery_gmv, d.delivery_time,
    d.delivery_rows IS NOT NULL AND NOT list_contains(d.identities,
        [r.customer_id, r.store_id, r.rider_id, coalesce(r.canonical_city, r.city)]) AS identity_conflict
FROM audit_orders r
CROSS JOIN LATERAL (VALUES
    ('exact ID', r.order_id),
    ('candidate ID after stripping terminal -R', regexp_replace(r.order_id, '-R$', ''))
) k(method, link_order_id)
LEFT JOIN delivery_lookup d ON d.scope = r.scope AND d.order_id = k.link_order_id
WHERE r.status = 'REFUNDED';

INSERT INTO audit_results
WITH scopes(scope) AS (VALUES ('raw'), ('diagnostically deduplicated')),
methods(method) AS (VALUES ('exact ID'), ('candidate ID after stripping terminal -R')),
counts AS (
    SELECT scope, method, count(*) AS n,
        count_if(ends_with(order_id, '-R')) AS suffixed,
        count_if(delivery_rows IS NULL) AS unmatched, count_if(delivery_rows > 0) AS linked,
        count_if(delivery_rows > 0 AND NOT identity_conflict) AS consistent,
        count_if(delivery_gmv > 0) AS comparable,
        count_if(delivery_rows > 0 AND (delivery_gmv IS NULL OR delivery_gmv <= 0)) AS ambiguous_amount,
        count_if(delivery_gmv > 0 AND abs(gmv_value) > delivery_gmv) AS exceeds,
        count_if(gmv_value >= 0) AS wrong_sign, count_if(gmv_value IS NULL) AS unknown_amount,
        count_if(identity_conflict) AS identity_conflicts,
        count_if(ist_ts < delivery_time) AS earlier,
        sum(abs(gmv_value)) AS absolute_gmv
    FROM refund_links GROUP BY scope, method
)
SELECT 'Refunds', metric, scope,
    CASE WHEN method = 'exact ID' THEN 'REFUNDED' ELSE 'REFUNDED / ' || method END,
    unit, coalesce(value, 0), coalesce(denominator, zero_denominator)
FROM scopes CROSS JOIN methods LEFT JOIN counts USING (scope, method)
CROSS JOIN LATERAL (VALUES
    ('refund records', 'rows', n, NULL, NULL),
    ('absolute refund GMV', 'INR', absolute_gmv, NULL, NULL),
    ('refund ID ends in -R', 'rows', suffixed, n, 0),
    ('linked to delivered order ID', 'rows', linked, n, 0),
    ('no delivered order ID match', 'rows', unmatched, n, 0),
    ('linked refund with matching identity', 'rows', consistent, linked, 0),
    ('comparable positive original GMV', 'rows', comparable, n, 0),
    ('linked original GMV unresolved or nonpositive', 'rows', ambiguous_amount, linked, 0),
    ('single refund exceeds original GMV', 'rows', exceeds, comparable, 0),
    ('wrong refund sign (zero or positive GMV)', 'rows', wrong_sign, n, 0),
    ('missing or invalid refund GMV', 'rows', unknown_amount, n, 0),
    ('linked refund identity conflict', 'rows', identity_conflicts, linked, 0),
    ('refund timestamp earlier than delivery record', 'rows', earlier, linked, 0)
) m(metric, unit, value, denominator, zero_denominator)
WHERE method = 'exact ID' OR metric NOT IN (
    'refund records', 'absolute refund GMV', 'refund ID ends in -R',
    'wrong refund sign (zero or positive GMV)', 'missing or invalid refund GMV'
);

CREATE TEMP VIEW refund_ids AS
SELECT scope, method, link_order_id, count(*) AS copies, max(delivery_gmv) AS delivery_gmv,
    sum(abs(gmv_value)) FILTER (WHERE gmv_value < 0) AS negative_refunds
FROM refund_links WHERE NOT blank(link_order_id) GROUP BY scope, method, link_order_id;

INSERT INTO audit_results
WITH scopes(scope) AS (VALUES ('raw'), ('diagnostically deduplicated')),
methods(method) AS (VALUES ('exact ID'), ('candidate ID after stripping terminal -R')),
groups AS (
    SELECT scope, method, count(*) AS n, count_if(copies > 1) AS multiple,
        sum(copies) AS refund_rows, sum(copies) FILTER (WHERE copies > 1) AS multiple_rows,
        sum(copies - 1) AS excess,
        count_if(delivery_gmv > 0) AS comparable,
        count_if(delivery_gmv > 0 AND negative_refunds > delivery_gmv) AS exceeds
    FROM refund_ids GROUP BY scope, method
)
SELECT 'Refunds', metric, scope,
    CASE WHEN method = 'exact ID' THEN 'REFUNDED with nonblank order ID' ELSE 'REFUNDED / ' || method END,
    unit, coalesce(value, 0), coalesce(denominator, 0)
FROM scopes CROSS JOIN methods LEFT JOIN groups USING (scope, method)
CROSS JOIN LATERAL (VALUES
    ('multiple refund records per ID', 'order IDs', multiple, n),
    ('refund records in repeated ID groups', 'rows', multiple_rows, refund_rows),
    ('refund records beyond first per repeated ID', 'excess rows', excess, refund_rows),
    ('comparable positive original GMV by ID', 'order IDs', comparable, n),
    ('cumulative negative refunds exceed original GMV', 'order IDs', exceeds, comparable)
) m(metric, unit, value, denominator);

INSERT INTO audit_results
SELECT 'Experiment', 'assignment group and date', 'raw',
    coalesce(experiment_group, '(NULL)') || ' / ' || coalesce(to_json(assigned_at)::VARCHAR, 'null'),
    'rows', count(*), (SELECT count(*) FROM raw.experiment_assignment)
FROM raw.experiment_assignment GROUP BY experiment_group, assigned_at
UNION ALL
SELECT 'Experiment', 'distinct customers by group', 'raw', coalesce(experiment_group, '(NULL)'),
    'customers', count(DISTINCT customer_id) FILTER (WHERE NOT blank(customer_id)), NULL
FROM raw.experiment_assignment GROUP BY experiment_group
UNION ALL
SELECT 'Experiment', metric, 'raw', 'assigned customer IDs', 'customers', value, n
FROM (UNPIVOT (
    SELECT count(*) AS n, count_if(key_rows > 1) AS "repeated assignments",
        count_if(group_values > 1) AS "conflicting assignment groups",
        count_if(date_values > 1) AS "conflicting assignment dates"
    FROM assignment_reference
) ON COLUMNS(* EXCLUDE n) INTO NAME metric VALUE value)
UNION ALL
SELECT 'Experiment', 'customer keys missing assignments', 'raw', 'customer table', 'customers',
    count_if(a.key_rows IS NULL), count(*)
FROM customer_reference c LEFT JOIN assignment_reference a USING (customer_id)
UNION ALL
SELECT 'Experiment', 'assigned customer keys missing customer record', 'raw', 'assignment table', 'customers',
    count_if(c.key_rows IS NULL), count(*)
FROM assignment_reference a LEFT JOIN customer_reference c USING (customer_id);

CREATE TEMP TABLE experiment_night AS
SELECT *,
    CASE WHEN experiment_group IN ('control', 'free_delivery') THEN experiment_group
         ELSE '(unassigned or unresolved)' END AS cohort
FROM order_context WHERE status = 'DELIVERED' AND test_flag = false
    AND night(ist_ts) AND ist_ts >= launch();

INSERT INTO audit_results
WITH scopes(scope) AS (VALUES ('raw'), ('diagnostically deduplicated')),
cohorts(cohort) AS (VALUES ('control'), ('free_delivery'), ('(unassigned or unresolved)')),
fees AS (
    SELECT scope, cohort, count(*) AS n, count_if(fee_value = 0) AS zero_fee,
        count_if(fee_value > 0) AS positive_fee, count_if(fee_value < 0) AS negative_fee,
        count_if(fee_value IS NULL) AS unknown_fee,
        count_if(ist_ts::DATE < assigned_date) AS before_assignment,
        count_if(assigned_date IS NULL) AS assignment_date_unknown,
        count_if(ist_ts::DATE >= assigned_date AND fee_value > 0) AS positive_fee_on_or_after_assignment,
        count_if(ist_ts::DATE >= assigned_date AND fee_value = 0) AS zero_fee_on_or_after_assignment,
        count_if(ist_ts::DATE >= assigned_date) AS date_eligible
    FROM experiment_night GROUP BY scope, cohort
)
SELECT 'Experiment', metric, scope, cohort, 'rows', coalesce(value, 0), denominator
FROM scopes CROSS JOIN cohorts LEFT JOIN fees USING (scope, cohort)
CROSS JOIN LATERAL (VALUES
    ('post-launch night non-test deliveries', n, NULL),
    ('zero fee', zero_fee, n), ('positive fee', positive_fee, n), ('negative fee', negative_fee, n),
    ('missing or invalid fee', unknown_fee, n), ('before assignment date', before_assignment, n),
    ('assignment date unavailable', assignment_date_unknown, n),
    ('on or after assignment date', date_eligible, n),
    ('positive fee on or after assignment date', positive_fee_on_or_after_assignment, date_eligible),
    ('zero fee on or after assignment date', zero_fee_on_or_after_assignment, date_eligible)
) m(metric, value, denominator)
UNION ALL
SELECT 'Experiment', 'exact post-launch night fee distribution (INR)', scope,
    cohort || ' / ' || coalesce(fee_value::VARCHAR, '(missing or invalid)'),
    'rows', count(*), sum(count(*)) OVER (PARTITION BY scope, cohort)
FROM experiment_night GROUP BY scope, cohort, fee_value;

CREATE TEMP VIEW audit_examples AS
WITH examples AS (
    SELECT 'Repeated records with differing fields' AS issue, order_id AS reference,
        coalesce(status, '(NULL)') || '; differing fields: ' || string_agg(column_name, ', ' ORDER BY column_name) AS detail
    FROM differing_fields WHERE across_statuses = 0 AND values_seen > 1
    GROUP BY order_id, status
    UNION ALL
    SELECT 'Exact duplicate group', order_id, status || '; copies: ' || copies::VARCHAR
    FROM exact_order_groups WHERE copies > 1
    UNION ALL
    SELECT 'Refund with no delivery ID', order_id, 'refund GMV ' || gmv || '; IST ' || coalesce(ist_ts::VARCHAR, '(unknown)')
    FROM refund_links WHERE scope = 'diagnostically deduplicated' AND method = 'exact ID' AND delivery_rows IS NULL
    UNION ALL
    SELECT 'Candidate refund-to-delivery match', order_id,
        link_order_id || '; refund GMV ' || gmv || '; delivery GMV ' || delivery_gmv::VARCHAR
    FROM refund_links WHERE scope = 'diagnostically deduplicated' AND method <> 'exact ID'
        AND delivery_rows > 0 AND NOT identity_conflict
    UNION ALL
    SELECT 'Discount exceeds GMV', order_id, status || ' / test ' || is_test
        || ' / discount ' || discount || ' INR / GMV ' || gmv || ' INR'
    FROM diagnostic_orders WHERE status <> 'REFUNDED' AND discount_value > gmv_value
    UNION ALL
    SELECT 'Test record missing customer reference', order_id, status || ' / customer ID ' || customer_id
    FROM order_context WHERE scope = 'diagnostically deduplicated' AND test_flag AND customer_key_rows IS NULL
    UNION ALL
    SELECT 'Customer city differs from order city', order_id, canonical_city || ' vs ' || customer_city
    FROM order_context WHERE scope = 'diagnostically deduplicated' AND canonical_city <> customer_city
    UNION ALL
    SELECT 'Night record at disabled store', order_id,
        status || '; ' || store_id || '; IST ' || ist_ts::VARCHAR
    FROM order_context WHERE scope = 'diagnostically deduplicated' AND night(ist_ts) AND night_enabled = false
    UNION ALL
    SELECT 'UTC conversion changes night/day', order_id, created_at || ' → ' || ist_ts::VARCHAR || ' IST'
    FROM diagnostic_orders WHERE ts_format = 'UTC Z' AND night(clock_ts) <> night(ist_ts)
    UNION ALL
    SELECT 'Pre-launch night record', order_id, status || '; IST ' || ist_ts::VARCHAR
    FROM diagnostic_orders WHERE night(ist_ts) AND ist_ts < launch()
    UNION ALL
    SELECT 'Free-delivery cohort charged positive fee', order_id,
        fee_value::VARCHAR || ' INR; IST ' || ist_ts::VARCHAR
    FROM experiment_night WHERE cohort = 'free_delivery' AND scope = 'diagnostically deduplicated'
        AND ist_ts::DATE >= assigned_date AND fee_value > 0
)
SELECT issue, reference, detail FROM (SELECT DISTINCT * FROM examples)
QUALIFY row_number() OVER (PARTITION BY issue ORDER BY reference, detail) <= 3;
