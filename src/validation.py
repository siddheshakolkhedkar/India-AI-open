"""Validate pipeline outputs and render their reconciliation reports."""

from decimal import Decimal

import duckdb


def validate_cleaning(connection: duckdb.DuckDBPyConnection) -> list[tuple[str, int]]:
    checks = connection.execute("""
        WITH order_checks AS (
            SELECT
                count(*) - count(DISTINCT o.order_id) AS nonunique,
                count_if(o.is_test IS DISTINCT FROM false) AS tests,
                count_if(o.status IS DISTINCT FROM 'DELIVERED') AS statuses,
                count_if(o.city IS NULL OR o.city NOT IN ('Bengaluru', 'Mumbai', 'Hyderabad', 'Gurugram'))
                    + (4 - count(DISTINCT o.city) FILTER (
                        WHERE o.city IN ('Bengaluru', 'Mumbai', 'Hyderabad', 'Gurugram')
                    )) AS cities,
                count_if(c.customer_id IS NULL OR s.store_id IS NULL OR r.rider_id IS NULL
                    OR a.customer_id IS NULL OR o.experiment_group IS DISTINCT FROM a.experiment_group
                    OR o.experiment_assigned_at IS DISTINCT FROM a.assigned_at
                    OR o.night_enabled IS DISTINCT FROM s.night_enabled) AS foreign_keys,
                count_if(o.city IS DISTINCT FROM c.city OR o.city IS DISTINCT FROM s.city
                    OR o.city IS DISTINCT FROM r.city) AS city_mismatches,
                count_if(o.order_date < c.signup_date) AS before_signup,
                count_if(o.net_gmv IS NULL OR o.net_gmv < 0 OR o.gmv <= 0 OR o.delivery_fee < 0) AS monetary,
                count_if(o.is_night AND NOT o.is_post_launch) AS prelaunch_night,
                count_if(o.is_night AND o.night_enabled IS DISTINCT FROM true) AS disabled_night,
                count_if(o.created_at_ist IS NULL
                    OR o.order_date IS DISTINCT FROM o.created_at_ist::DATE
                    OR o.order_hour IS DISTINCT FROM hour(o.created_at_ist)
                    OR o.week_start IS DISTINCT FROM date_trunc('week', o.created_at_ist)::DATE
                    OR o.week_number IS DISTINCT FROM date_diff('day', phase3_first_week(), o.week_start) // 7 + 1
                    OR o.week_number NOT BETWEEN 1 AND 16
                    OR o.is_post_launch IS DISTINCT FROM (o.created_at_ist >= phase3_launch())
                    OR o.post_launch_week IS DISTINCT FROM CASE WHEN o.is_post_launch THEN o.week_number - 8 END
                    OR (o.is_post_launch AND o.post_launch_week NOT BETWEEN 1 AND 8)
                    OR o.is_night IS DISTINCT FROM (hour(o.created_at_ist) BETWEEN 0 AND 3)
                    OR o.time_band IS DISTINCT FROM CASE WHEN o.is_night THEN 'Night' ELSE 'Day' END
                    OR o.is_on_time IS DISTINCT FROM (o.delivered_minutes <= o.promised_minutes)) AS features,
                count(*) - count(*) FILTER (WHERE o.time_band IN ('Night', 'Day')) AS unclassified,
                count_if(o.refund_amount IS DISTINCT FROM coalesce(f.refund_amount, 0)
                    OR o.is_refunded IS DISTINCT FROM (f.original_order_id IS NOT NULL)
                    OR o.net_gmv IS DISTINCT FROM o.gmv - o.refund_amount) AS refund_values
            FROM clean.orders o
            LEFT JOIN clean.customers c USING (customer_id)
            LEFT JOIN clean.stores s USING (store_id)
            LEFT JOIN clean.riders r USING (rider_id)
            LEFT JOIN clean.experiment_assignment a USING (customer_id)
            LEFT JOIN phase3_refund_totals f ON f.original_order_id = o.order_id
        ), refund_checks AS (
            SELECT count_if(NOT excluded_as_test AND delivery_matches = 0) AS unmatched,
                count_if(NOT excluded_as_test AND delivery_matches > 1) AS ambiguous,
                count_if(NOT excluded_as_test AND NOT ends_with(order_id, '-R')) AS suffix,
                count_if(NOT excluded_as_test AND delivery_matches = 1 AND NOT identity_matches) AS identity,
                count_if(NOT excluded_as_test AND gmv >= 0) AS sign
            FROM phase3_refund_linkage
        ), fixture(source_ts, expected_ist, is_night, is_post_launch) AS (
            VALUES
                ('2026-09-27 23:59:59', TIMESTAMP '2026-09-27 23:59:59', false, false),
                ('2026-09-27T18:29:59Z', TIMESTAMP '2026-09-27 23:59:59', false, false),
                ('2026-09-27T18:30:00Z', TIMESTAMP '2026-09-28 00:00:00', true, true),
                ('2026-09-28 00:00:00', TIMESTAMP '2026-09-28 00:00:00', true, true),
                ('2026-09-28 03:59:59', TIMESTAMP '2026-09-28 03:59:59', true, true),
                ('2026-09-28 04:00:00', TIMESTAMP '2026-09-28 04:00:00', false, true)
        )
        SELECT * FROM phase3_input_checks
        UNION ALL SELECT 'Conflicting normalized transaction identities', count(*) FROM phase3_conflicting_identities
        UNION ALL SELECT check_name, coalesce(violations, 0)
        FROM order_checks o CROSS JOIN refund_checks r
        CROSS JOIN LATERAL (VALUES
            ('Missing or duplicate delivered order IDs', o.nonunique),
            ('Test records in clean.orders', o.tests),
            ('Non-delivered records in clean.orders', o.statuses),
            ('Missing or unexpected canonical cities', o.cities),
            ('Missing or inconsistent dimensions and assignments', o.foreign_keys),
            ('City mismatches with customers, stores or riders', o.city_mismatches),
            ('Deliveries before customer signup', o.before_signup),
            ('Negative or missing net GMV, nonpositive delivered GMV or negative fees', o.monetary),
            ('Pre-launch night deliveries', o.prelaunch_night),
            ('Night deliveries at stores without night service', o.disabled_night),
            ('Inconsistent date, week, time, launch or on-time features', o.features),
            ('Deliveries outside the Night and Day partition', o.unclassified),
            ('Incorrect per-delivery refund or net GMV values', o.refund_values),
            ('Unmatched non-test refunds', r.unmatched),
            ('Ambiguous non-test refund links', r.ambiguous),
            ('Non-test refund IDs without the terminal suffix', r.suffix),
            ('Non-test refund identity mismatches', r.identity),
            ('Nonnegative non-test refund GMV', r.sign)
        ) v(check_name, violations)
        UNION ALL
        SELECT 'Cumulative refunds exceeding original GMV', count(*)
        FROM phase3_refund_totals f JOIN phase3_deliveries d ON f.original_order_id = d.order_id
        WHERE f.refund_amount > d.gmv
        UNION ALL
        SELECT 'Invalid discounts after test removal', count(*) FROM phase3_deduplicated t
        WHERE NOT t.is_test AND (
            (t.status <> 'REFUNDED' AND (t.discount < 0 OR t.discount > t.gmv))
            OR (t.status = 'REFUNDED' AND t.discount < 0 AND EXISTS (
                SELECT 1 FROM clean.refunds r WHERE r.order_id = t.order_id
            ))
        )
        UNION ALL
        SELECT 'Launch, night and IST conversion boundary fixture failures', count(*) FROM fixture
        WHERE phase3_ist(source_ts) IS DISTINCT FROM expected_ist
            OR phase3_night(phase3_ist(source_ts)) IS DISTINCT FROM is_night
            OR phase3_post_launch(phase3_ist(source_ts)) IS DISTINCT FROM is_post_launch
        UNION ALL
        SELECT 'Rows lost or added during type, city and timestamp normalization',
            abs((SELECT count(*) FROM raw.orders) - (SELECT count(*) FROM clean.normalized_transactions))
        UNION ALL
        SELECT 'Delivered count changes after dimension and refund joins',
            abs((SELECT count(*) FROM phase3_deliveries) - (SELECT count(*) FROM clean.orders))
        UNION ALL
        SELECT 'Refund count changes after test exclusion and linkage',
            abs((SELECT count(*) FROM phase3_refund_linkage WHERE NOT excluded_as_test)
                - (SELECT count(*) FROM clean.refunds))
        UNION ALL
        SELECT 'Test refund records or refunds of test deliveries in clean.refunds', count(*)
        FROM clean.refunds r JOIN phase3_refund_linkage l USING (order_id)
        WHERE l.excluded_as_test
        UNION ALL
        SELECT 'Refund groups lost or multiplied in the delivery join',
            abs(count(*) FILTER (WHERE is_refunded) - (SELECT count(*) FROM phase3_refund_totals))
        FROM clean.orders
        UNION ALL
        SELECT 'Refund amount does not reconcile between refunds and orders',
            (coalesce(sum(refund_amount), 0) IS DISTINCT FROM
                (SELECT coalesce(sum(refund_amount), 0) FROM clean.refunds))::INTEGER
        FROM clean.orders
        UNION ALL
        SELECT 'Total GMV less refunds does not equal total net GMV',
            (coalesce(sum(gmv), 0) - coalesce(sum(refund_amount), 0)
                IS DISTINCT FROM coalesce(sum(net_gmv), 0))::INTEGER
        FROM clean.orders
        ORDER BY 1
    """).fetchall()
    failures = [f"{name} ({count:,})" for name, count in checks if count != 0]
    if failures:
        raise ValueError("Cleaning validation failed: " + ", ".join(failures))
    return checks


def render_reconciliation(
    connection: duckdb.DuckDBPyConnection, checks: list[tuple[str, int]]
) -> str:
    raw_counts = connection.execute("""
        SELECT 'raw.orders', count(*) FROM raw.orders
        UNION ALL SELECT 'raw.customers', count(*) FROM raw.customers
        UNION ALL SELECT 'raw.stores', count(*) FROM raw.stores
        UNION ALL SELECT 'raw.riders', count(*) FROM raw.riders
        UNION ALL SELECT 'raw.experiment_assignment', count(*) FROM raw.experiment_assignment
        UNION ALL SELECT 'raw.rider_costs', count(*) FROM raw.rider_costs
        UNION ALL SELECT 'raw.cost_sheet', count(*) FROM raw.cost_sheet
    """).fetchall()
    status_counts = connection.execute("""
        WITH stages AS (
            SELECT status, 'raw' AS stage, count(*) AS n FROM raw.orders GROUP BY status
            UNION ALL SELECT status, 'deduplicated', count(*) FROM phase3_deduplicated GROUP BY status
            UNION ALL SELECT status, 'non-test', count(*) FROM phase3_deduplicated WHERE NOT is_test GROUP BY status
        )
        SELECT status, sum(n) FILTER (WHERE stage = 'raw'),
            coalesce(sum(n) FILTER (WHERE stage = 'deduplicated'), 0),
            coalesce(sum(n) FILTER (WHERE stage = 'non-test'), 0)
        FROM stages GROUP BY status ORDER BY status
    """).fetchall()
    raw_orders = dict(raw_counts)["raw.orders"]
    dedup = sum(row[2] for row in status_counts)
    after_flagged_tests = sum(row[3] for row in status_counts)
    cancelled, = connection.execute("SELECT count(*) FROM phase3_cancelled").fetchone()
    normalized, mapped, utc = connection.execute("""
        SELECT count(*), count(*) FILTER (WHERE raw_city <> city),
            count(*) FILTER (WHERE ends_with(raw_created_at, 'Z'))
        FROM clean.normalized_transactions
    """).fetchone()
    refund_counts = connection.execute("""
        SELECT count(*), count(*) FILTER (WHERE is_test),
            count(*) FILTER (WHERE NOT is_test AND excluded_as_test),
            count(*) FILTER (WHERE NOT excluded_as_test AND delivery_matches = 1 AND identity_matches),
            count(DISTINCT original_order_id) FILTER (WHERE NOT excluded_as_test),
            coalesce(sum(abs(gmv)), 0), coalesce(sum(abs(gmv)) FILTER (WHERE excluded_as_test), 0)
        FROM phase3_refund_linkage
    """).fetchone()
    refund_events, flagged_refunds, test_delivery_refunds, linked_refunds, refund_targets, gross_refunds, test_refund_amount = refund_counts
    raw_refunds, raw_refund_amount, exact_matches = connection.execute("""
        SELECT count(*), coalesce(sum(abs(gmv)), 0),
            count(*) FILTER (WHERE EXISTS (
                SELECT 1 FROM raw.orders d WHERE d.order_id = t.order_id AND d.status = 'DELIVERED'
            ))
        FROM clean.normalized_transactions t WHERE t.status = 'REFUNDED'
    """).fetchone()
    final, night, day, prelaunch, postlaunch, gmv, refund_amount, net_gmv = connection.execute("""
        SELECT count(*), count(*) FILTER (WHERE is_night), count(*) FILTER (WHERE NOT is_night),
            count(*) FILTER (WHERE NOT is_post_launch), count(*) FILTER (WHERE is_post_launch),
            coalesce(sum(gmv), 0), coalesce(sum(refund_amount), 0), coalesce(sum(net_gmv), 0)
        FROM clean.orders
    """).fetchone()

    after_test_refunds = after_flagged_tests - test_delivery_refunds
    stages = [
        ("Type conversion", raw_orders, normalized, 0, 0),
        ("City standardization", normalized, normalized, 0, 0),
        ("IST timestamp standardization", normalized, normalized, 0, 0),
        ("Deduplicate by order ID and status", normalized, dedup, normalized - dedup, 0),
        ("Exclude flagged test transactions", dedup, after_flagged_tests, dedup - after_flagged_tests, 0),
        ("Exclude other refunds of test deliveries", after_flagged_tests, after_test_refunds,
         test_delivery_refunds, 0),
        ("Separate cancellations", after_test_refunds, after_test_refunds - cancelled, cancelled, 0),
        ("Incorporate refund events", after_test_refunds - cancelled, final, 0, linked_refunds),
        ("Dimension joins and feature derivation", final, final, 0, 0),
    ]

    return "\n".join([
        "# Zippto Night Owl cleaning reconciliation",
        "",
        f"The pipeline published **{final:,} valid deliveries** to `clean.orders` and passed all "
        f"**{len(checks)} validation checks**.",
        "",
        "## Raw tables",
        "",
        "| Table | Raw rows |",
        "| --- | ---: |",
        *(f"| `{table}` | {count:,} |" for table, count in raw_counts),
        "",
        "## Transaction reconciliation",
        "",
        "| Step | Before | After | Rows excluded or excess | Refund events incorporated |",
        "| --- | ---: | ---: | ---: | ---: |",
        *(f"| {step} | {before:,} | {after:,} | {removed:,} | {incorporated:,} |"
          for step, before, after, removed, incorporated in stages),
        "",
        f"City mapping standardized {mapped:,} raw rows. The pipeline converted {utc:,} UTC timestamps to local IST.",
        "The non-test column below excludes flagged transactions. Refunds linked to test deliveries "
        "are then excluded separately.",
        "",
        "| Status | Raw | Deduplicated | After flagged test exclusion |",
        "| --- | ---: | ---: | ---: |",
        *(f"| {status} | {raw:,} | {unique:,} | {non_test:,} |" for status, raw, unique, non_test in status_counts),
        "",
        "## Refund linkage and delivery totals",
        "",
        f"- {raw_refunds:,} raw refund events total INR {Decimal(raw_refund_amount):,.2f} in absolute GMV. "
        f"Direct order-ID matching links {exact_matches:,} of those events to a delivery.",
        f"- {refund_events:,} deduplicated refund events total INR {Decimal(gross_refunds):,.2f}. "
        f"Test exclusions cover {flagged_refunds:,} flagged refund events and {test_delivery_refunds:,} "
        f"additional events linked to test deliveries, together worth INR {Decimal(test_refund_amount):,.2f}.",
        f"- Terminal `-R` linkage validated {linked_refunds:,} refund events against {refund_targets:,} "
        "original deliveries. The refund event table retains the refund IDs and timestamps.",
        f"- Delivered GMV is INR {Decimal(gmv):,.2f}. Incorporated refunds total INR "
        f"{Decimal(refund_amount):,.2f}, yielding INR {Decimal(net_gmv):,.2f} net GMV.",
        f"- Night deliveries total {night:,} and day deliveries total {day:,}. "
        f"There are {prelaunch:,} pre-launch and {postlaunch:,} post-launch deliveries.",
        "",
        "## Validation outcomes",
        "",
        "| Check | Violations | Result |",
        "| --- | ---: | --- |",
        *(f"| {name} | {count:,} | PASS |" for name, count in checks),
        "",
        "## Cleaning decisions",
        "",
        "- The normalized transaction table retains each source row and its original ID, city, timestamp "
        "and typed-field inputs. Monetary values use two decimal places. Delivery minutes retain fractional "
        "values, and blanks in optional fields become NULL.",
        "- Recognized city aliases are mapped across orders and dimensions. UTC timestamps ending in Z "
        "are converted explicitly to Asia/Kolkata. Naive local timestamps are retained.",
        "- Status is part of transaction identity. For equivalent repeats, the representative is chosen "
        "by lexical source order (app before legacy POS), followed by original values. A conflicting "
        "normalized payload fails the transaction.",
        "- The suffix rule is supported by observed delivery matches and the customer, store, rider, city, "
        "sign and cumulative amount checks. Refund amounts are aggregated at the original delivery key "
        "and inherit its date, time band, city and experiment group through the left join.",
        "- Weeks start on Monday and are anchored to August 3, 2026. Night runs from 00:00 up to 04:00 IST "
        "and launch starts September 28, 2026 at 00:00 IST.",
        "- Dimensions are joined without dropping deliveries. The cost sheet stays in the raw schema for "
        "later use.",
        "",
    ])


def validate_unit_economics(connection: duckdb.DuckDBPyConnection) -> list[tuple[str, int]]:
    checks = connection.execute("""
        WITH calendar_bounds AS (
            SELECT phase3_launch()::DATE AS first_date, max(order_date) AS last_date,
                greatest(0, date_diff('day', phase3_launch()::DATE, max(order_date)) + 1) AS days
            FROM clean.orders
        ), calendar_by_store AS (
            SELECT store_id, count(*) AS nights, count(DISTINCT operating_date) AS unique_dates,
                min(operating_date) AS first_date, max(operating_date) AS last_date
            FROM analytics.store_night_economics GROUP BY store_id
        ), calendar_totals AS (
            SELECT count(*) AS nights, coalesce(sum(fixed_store_cost), 0) AS total_fixed,
                coalesce(sum(fixed_store_cost) FILTER (WHERE zero_order_flag), 0) AS unallocated_fixed
            FROM analytics.store_night_economics
        ), nightly_orders AS (
            SELECT store_id, order_date, count(*) AS orders, sum(allocated_store_cost) AS total_allocated,
                sum(gmv) AS gmv, sum(refund_amount) AS refund_amount, sum(net_gmv) AS net_gmv,
                sum(discount) AS discount, sum(delivery_fee) AS delivery_fee, sum(merchandise_margin) AS merchandise_margin,
                sum(net_revenue) AS net_revenue, sum(rider_cost) AS rider_cost, sum(packaging_cost) AS packaging_cost,
                sum(variable_cost) AS variable_cost, sum(variable_cm) AS variable_cm
            FROM analytics.order_economics WHERE is_night AND is_post_launch GROUP BY store_id, order_date
        ), night_checks AS (
            SELECT
                count(*) FILTER (WHERE n.store_id IS NULL) AS unmatched,
                count(*) FILTER (WHERE n.night_orders IS DISTINCT FROM coalesce(e.orders, 0)
                    OR n.total_gmv IS DISTINCT FROM coalesce(e.gmv, 0)
                    OR n.total_refund_amount IS DISTINCT FROM coalesce(e.refund_amount, 0)
                    OR n.total_net_gmv IS DISTINCT FROM coalesce(e.net_gmv, 0)
                    OR n.total_discount IS DISTINCT FROM coalesce(e.discount, 0)
                    OR n.total_delivery_fee IS DISTINCT FROM coalesce(e.delivery_fee, 0)
                    OR n.total_merchandise_margin IS DISTINCT FROM coalesce(e.merchandise_margin, 0)
                    OR n.total_net_revenue IS DISTINCT FROM coalesce(e.net_revenue, 0)
                    OR n.total_rider_cost IS DISTINCT FROM coalesce(e.rider_cost, 0)
                    OR n.total_packaging_cost IS DISTINCT FROM coalesce(e.packaging_cost, 0)
                    OR n.total_variable_cost IS DISTINCT FROM coalesce(e.variable_cost, 0)
                    OR n.total_variable_cm IS DISTINCT FROM coalesce(e.variable_cm, 0)
                    OR n.total_contribution_margin IS DISTINCT FROM n.total_variable_cm - n.fixed_store_cost
                ) AS waterfall,
                count(*) FILTER (WHERE e.orders > 0 AND e.total_allocated IS DISTINCT FROM n.fixed_store_cost)
                    AS unbalanced
            FROM analytics.store_night_economics n
            FULL JOIN nightly_orders e ON e.store_id = n.store_id AND e.order_date = n.operating_date
        ), order_checks AS (
            SELECT
                count(*) FILTER (WHERE o.order_id IS NULL OR e.order_id IS NULL
                    OR e.gmv IS DISTINCT FROM o.gmv OR e.discount IS DISTINCT FROM o.discount
                    OR e.delivery_fee IS DISTINCT FROM o.delivery_fee OR e.refund_amount IS DISTINCT FROM o.refund_amount
                    OR e.net_gmv IS DISTINCT FROM o.net_gmv OR e.order_hour IS DISTINCT FROM o.order_hour
                    OR e.city IS DISTINCT FROM o.city OR e.store_id IS DISTINCT FROM o.store_id
                    OR e.week_start IS DISTINCT FROM o.week_start OR e.order_date IS DISTINCT FROM o.order_date
                    OR e.time_band IS DISTINCT FROM o.time_band OR e.is_night IS DISTINCT FROM o.is_night
                    OR e.is_post_launch IS DISTINCT FROM o.is_post_launch) AS source,
                count(*) FILTER (WHERE r.order_hour IS NULL OR e.rider_cost IS DISTINCT FROM r.rider_cost) AS rider,
                count(*) FILTER (WHERE e.packaging_cost IS DISTINCT FROM p.packaging_cost_per_order) AS packaging,
                count(*) FILTER (WHERE NOT (e.is_post_launch AND e.is_night)
                    AND e.allocated_store_cost IS DISTINCT FROM 0) AS outside_night,
                count(*) FILTER (WHERE e.is_post_launch AND e.is_night AND (
                    n.store_id IS NULL OR n.night_orders = 0 OR n.city IS DISTINCT FROM e.city
                    OR e.allocated_store_cost IS NULL
                    OR abs(e.allocated_store_cost * n.night_orders - n.fixed_store_cost)
                        > n.night_orders * 0.000000000001::DECIMAL(13, 12)
                )) AS night_share,
                count(*) FILTER (WHERE e.gross_margin_on_goods IS DISTINCT FROM p.gross_margin_on_goods
                    OR e.discounted_gmv IS DISTINCT FROM o.gmv - o.discount
                    OR e.merchandise_margin IS DISTINCT FROM p.gross_margin_on_goods * (o.gmv - o.discount)
                    OR e.net_revenue IS DISTINCT FROM e.merchandise_margin + o.delivery_fee
                    OR e.variable_cost IS DISTINCT FROM r.rider_cost + p.packaging_cost_per_order
                    OR e.variable_cm IS DISTINCT FROM e.net_revenue - e.variable_cost
                    OR e.contribution_margin IS DISTINCT FROM e.variable_cm - e.allocated_store_cost) AS waterfall
            FROM clean.orders o FULL JOIN analytics.order_economics e USING (order_id)
            CROSS JOIN phase4_cost_parameters p
            LEFT JOIN phase4_rider_costs r ON r.order_hour = o.order_hour
            LEFT JOIN analytics.store_night_economics n ON n.store_id = e.store_id AND n.operating_date = e.order_date
        ), baseline AS (
            SELECT is_post_launch, count(*) AS delivered_orders, sum(gmv) AS total_gmv,
                sum(refund_amount) AS total_refund_amount, sum(net_gmv) AS total_net_gmv,
                sum(discount) AS total_discount, sum(delivery_fee) AS total_delivery_fee,
                sum(merchandise_margin) AS total_merchandise_margin, sum(net_revenue) AS total_net_revenue,
                sum(rider_cost) AS total_rider_cost, sum(packaging_cost) AS total_packaging_cost,
                sum(variable_cost) AS total_variable_cost, sum(variable_cm) AS total_variable_cm,
                sum(allocated_store_cost) AS total_allocated_store_cost,
                CASE WHEN is_post_launch THEN (SELECT unallocated_fixed FROM calendar_totals) ELSE 0 END
                    AS total_unallocated_store_cost,
                CASE WHEN is_post_launch THEN (SELECT total_fixed FROM calendar_totals) ELSE 0 END
                    AS total_fixed_store_cost,
                sum(variable_cm) - CASE WHEN is_post_launch THEN (SELECT total_fixed FROM calendar_totals) ELSE 0 END
                    AS total_contribution_margin
            FROM analytics.order_economics GROUP BY is_post_launch
        ), grains(grain) AS (VALUES ('overall'), ('city'), ('hour'), ('city_hour'), ('week'), ('store')),
        expected AS (
            SELECT grain, baseline.* FROM grains CROSS JOIN baseline
        ), actual AS (
            SELECT grain, is_post_launch, sum(delivered_orders) AS delivered_orders, sum(COLUMNS('^total_'))
            FROM analytics.economics_summary GROUP BY grain, is_post_launch
        ), rollup_differences AS (
            (SELECT * FROM expected EXCEPT ALL SELECT * FROM actual)
            UNION ALL
            (SELECT * FROM actual EXCEPT ALL SELECT * FROM expected)
        )
        SELECT * FROM phase4_cost_checks
        UNION ALL SELECT check_name, violations FROM order_checks o CROSS JOIN night_checks n
        CROSS JOIN LATERAL (VALUES
            ('Order economics preserves source rows and values', o.source),
            ('All orders have the correct hourly rider cost', o.rider),
            ('All orders have the configured packaging expense', o.packaging),
            ('No day or pre-launch deliveries receive night fixed costs', o.outside_night),
            ('Each night order matches its enabled store-night and equal cost share', o.night_share),
            ('Order-level revenue, variable costs and contribution reconcile', o.waterfall),
            ('All occupied nights have a calendar row', n.unmatched),
            ('Store-night revenue and costs reconcile without join duplication', n.waterfall),
            ('Occupied store-night allocations reconcile exactly', n.unbalanced)
        ) v(check_name, violations)
        UNION ALL
        SELECT 'Order economics count matches clean.orders', abs(count(*) - (SELECT count(*) FROM clean.orders))
        FROM analytics.order_economics
        UNION ALL
        SELECT 'Order economics IDs remain unique and nonnull', count(*) - count(DISTINCT order_id)
        FROM analytics.order_economics
        UNION ALL
        SELECT 'Every enabled store has each date from launch through the last delivery', count(*)
        FROM (SELECT * FROM clean.stores WHERE night_enabled) s FULL JOIN calendar_by_store c USING (store_id)
        CROSS JOIN calendar_bounds b
        WHERE s.store_id IS NULL OR c.nights IS DISTINCT FROM b.days
            OR c.unique_dates IS DISTINCT FROM b.days OR c.first_date IS DISTINCT FROM b.first_date
            OR c.last_date IS DISTINCT FROM b.last_date
        UNION ALL
        SELECT 'Store-night calendar count equals enabled stores times calendar days',
            abs(nights - days * (SELECT count(*) FROM clean.stores WHERE night_enabled))
        FROM calendar_totals CROSS JOIN calendar_bounds
        UNION ALL
        SELECT 'Calendar fixed cost equals configured cost times expected store-nights',
            (total_fixed IS DISTINCT FROM days * (SELECT count(*) FROM clean.stores WHERE night_enabled)
                * p.fixed_cost_per_store_night)::INTEGER
        FROM calendar_totals CROSS JOIN calendar_bounds CROSS JOIN phase4_cost_parameters p
        UNION ALL
        SELECT 'Calendar store, date, fixed cost and zero-order margins are valid', count(*)
        FROM analytics.store_night_economics n
        LEFT JOIN clean.stores s USING (store_id) CROSS JOIN phase4_cost_parameters p
        WHERE s.night_enabled IS DISTINCT FROM true OR n.city IS DISTINCT FROM s.city
            OR n.week_start IS DISTINCT FROM date_trunc('week', n.operating_date)::DATE
            OR n.fixed_store_cost IS DISTINCT FROM p.fixed_cost_per_store_night
            OR n.zero_order_flag IS DISTINCT FROM (n.night_orders = 0)
            OR (n.zero_order_flag AND (n.total_contribution_margin IS DISTINCT FROM -n.fixed_store_cost
                OR n.fixed_cost_per_order IS NOT NULL OR n.contribution_margin_per_order IS NOT NULL))
        UNION ALL
        SELECT 'Allocated and idle fixed costs sum exactly to calendar cost',
            (total_fixed IS DISTINCT FROM unallocated_fixed +
                (SELECT coalesce(sum(allocated_store_cost), 0) FROM analytics.order_economics))::INTEGER
        FROM calendar_totals
        UNION ALL
        SELECT 'Revenue and expenses reconcile across the ' || grain || ' rollup', count(d.grain)
        FROM grains LEFT JOIN rollup_differences d USING (grain) GROUP BY grain
        UNION ALL
        SELECT 'Hourly and city-hour outputs retain all IST hours',
            (24 - (SELECT count(DISTINCT order_hour) FROM analytics.hourly_economics WHERE order_hour BETWEEN 0 AND 23))
            + ((SELECT count(DISTINCT city) FROM clean.stores) * 24
                - (SELECT count(DISTINCT (city, order_hour)) FROM analytics.city_hour_economics
                   WHERE order_hour BETWEEN 0 AND 23))
        UNION ALL
        SELECT 'Hourly rollups separate idle fixed costs into a blank-hour row',
            (unallocated_fixed IS DISTINCT FROM (SELECT coalesce(sum(total_fixed_store_cost), 0)
                FROM analytics.hourly_economics WHERE order_hour IS NULL))::INTEGER
            + (SELECT count(*) FROM analytics.economics_summary WHERE grain IN ('hour', 'city_hour') AND (
                (order_hour IS NULL AND (delivered_orders <> 0 OR total_net_revenue <> 0 OR total_allocated_store_cost <> 0))
                OR (order_hour IS NOT NULL AND total_unallocated_store_cost <> 0)
            ))
        FROM calendar_totals
        UNION ALL
        SELECT 'Zero denominators produce NULL financial ratios', count(*)
        FROM analytics.economics_summary
        WHERE (delivered_orders = 0 AND (average_order_value IS NOT NULL OR net_revenue_per_order IS NOT NULL
                OR rider_cost_per_order IS NOT NULL OR fixed_cost_per_order IS NOT NULL
                OR variable_cm_per_order IS NOT NULL OR contribution_margin_per_order IS NOT NULL))
            OR (total_gmv = 0 AND contribution_margin_pct_of_gmv IS NOT NULL)
        UNION ALL
        SELECT 'Night break-even and sensitivity use the observed fixed and variable totals',
            count(*) FILTER (WHERE b.current_contribution_surplus_or_shortfall IS DISTINCT FROM n.total_contribution_margin
                OR b.total_fixed_store_cost IS DISTINCT FROM n.total_fixed_store_cost
                OR b.total_variable_cm IS DISTINCT FROM n.total_variable_cm
                OR b.delivered_orders IS DISTINCT FROM n.delivered_orders)
            + (SELECT count(*) FROM analytics.night_demand_sensitivity s
                WHERE s.projected_contribution_margin IS DISTINCT FROM s.projected_variable_cm - s.total_fixed_store_cost)
        FROM analytics.night_break_even b CROSS JOIN analytics.post_launch_time_band n
        WHERE b.scope = 'Overall' AND n.time_band = 'Night'
        ORDER BY 1
    """).fetchall()
    failures = [f"{name} ({count:,})" for name, count in checks if count != 0]
    if failures:
        raise ValueError("Unit economics validation failed: " + ", ".join(failures))
    return checks

def unit_economics_exports(connection: duckdb.DuckDBPyConnection) -> dict[str, tuple[list[str], list[tuple]]]:
    queries = {
        "city_unit_economics.csv": """
            SELECT a.*, b.* EXCLUDE (scope, city, store_id, delivered_orders, total_fixed_store_cost, total_variable_cm)
            FROM analytics.city_time_band a
            LEFT JOIN analytics.night_break_even b ON a.city = b.city AND a.time_band = 'Night' AND b.scope = 'City'
            ORDER BY a.city, a.time_band
        """,
        "hourly_unit_economics.csv": """
            SELECT 'Overall' AS scope, NULL::VARCHAR AS city, * FROM analytics.hourly_economics
            UNION ALL BY NAME
            SELECT 'City' AS scope, * FROM analytics.city_hour_economics
            ORDER BY scope DESC, city, order_hour NULLS LAST
        """,
        "store_unit_economics.csv": """
            SELECT a.*, b.* EXCLUDE (scope, city, store_id, delivered_orders, total_fixed_store_cost, total_variable_cm)
            FROM analytics.night_store_summary a
            JOIN analytics.night_break_even b ON a.city = b.city AND a.store_id = b.store_id AND b.scope = 'Store'
            ORDER BY a.city, a.store_id
        """,
    }
    exports = {}
    for filename, query in queries.items():
        result = connection.execute(query)
        exports[filename] = ([column[0] for column in result.description], result.fetchall())
    return exports


def render_unit_economics(
    connection: duckdb.DuckDBPyConnection,
    checks: list[tuple[str, int]],
    cleaning_checks: list[tuple[str, int]],
) -> str:
    def select(query):
        result = connection.execute(query)
        columns = [column[0] for column in result.description]
        return [dict(zip(columns, row)) for row in result.fetchall()]

    def money(value):
        return f"{value:,.2f}" if value is not None else "—"

    def percent(value):
        return f"{value:,.2f}%" if value is not None else "—"

    def table(headers, rows):
        def line(cells):
            return "| " + " | ".join(str(cell) for cell in cells) + " |"
        return "\n".join([line(headers), line(["---"] * len(headers)), *(line(row) for row in rows)])

    bands = {row["time_band"]: row for row in select("SELECT * FROM analytics.post_launch_time_band")}
    night, day = bands["Night"], bands["Day"]
    cities = select("""
        SELECT * FROM analytics.city_time_band WHERE time_band = 'Night'
        ORDER BY contribution_margin_per_order DESC NULLS LAST, city
    """)
    lowest_city = cities[-1]
    hours = select("SELECT * FROM analytics.hourly_economics ORDER BY order_hour NULLS LAST")
    stores = select("SELECT * FROM analytics.night_store_summary ORDER BY total_contribution_margin DESC, store_id")
    break_even = select("SELECT * FROM analytics.night_break_even ORDER BY scope = 'Overall' DESC, scope, city, store_id")
    overall = break_even[0]
    scenarios = select("SELECT * FROM analytics.night_demand_sensitivity ORDER BY growth_pct")
    costs, = select("SELECT * FROM phase4_cost_parameters")
    calendar, = select("""
        SELECT min(operating_date) AS first_date, max(operating_date) AS last_date,
            count(DISTINCT operating_date) AS operating_dates, count(DISTINCT store_id) AS enabled_stores,
            count(*) AS store_nights, count(*) FILTER (WHERE zero_order_flag) AS idle_nights,
            coalesce(sum(fixed_store_cost) FILTER (WHERE zero_order_flag), 0) AS idle_fixed,
            coalesce(sum(fixed_store_cost) FILTER (WHERE NOT zero_order_flag), 0) AS occupied_fixed,
            coalesce(sum(fixed_store_cost), 0) AS total_fixed
        FROM analytics.store_night_economics
    """)
    waterfall_metrics = [
        ("Delivered orders", "delivered_orders"), ("GMV", "total_gmv"),
        ("Refund amount, tracked separately", "total_refund_amount"), ("Net GMV", "total_net_gmv"),
        ("Discounts", "total_discount"), ("Delivery fees", "total_delivery_fee"),
        ("Merchandise margin", "total_merchandise_margin"), ("Net revenue", "total_net_revenue"),
        ("Rider cost", "total_rider_cost"), ("Packaging", "total_packaging_cost"),
        ("Variable cost", "total_variable_cost"), ("Variable contribution", "total_variable_cm"),
        ("Allocated fixed store cost", "total_allocated_store_cost"),
        ("Unallocated idle-store cost", "total_unallocated_store_cost"),
        ("Total fixed store cost", "total_fixed_store_cost"), ("Final contribution margin", "total_contribution_margin"),
        ("Average order value", "average_order_value"), ("Net revenue per order", "net_revenue_per_order"),
        ("Rider cost per order", "rider_cost_per_order"), ("Fixed cost per order", "fixed_cost_per_order"),
        ("Variable contribution per order", "variable_cm_per_order"),
        ("Final contribution per order", "contribution_margin_per_order"),
        ("Contribution as % of GMV", "contribution_margin_pct_of_gmv"),
    ]

    def waterfall_value(row, key):
        if key == "delivered_orders":
            return f"{row[key]:,}"
        if key == "contribution_margin_pct_of_gmv":
            return percent(row[key])
        return money(row[key])

    return "\n\n".join([
        "# Zippto Night Owl unit economics",
        "## Executive financial summary",
        f"Post-launch night deliveries generated INR {money(night['total_variable_cm'])} in variable contribution "
        f"and INR {money(night['total_contribution_margin'])} after fixed store costs. "
        f"Contribution per delivery was INR {money(night['contribution_margin_per_order'])} at night "
        f"and INR {money(day['contribution_margin_per_order'])} during the day. "
        f"{lowest_city['city']} had the lowest night contribution per order at "
        f"INR {money(lowest_city['contribution_margin_per_order'])}.",
        "## Financial formulas and assumptions",
        f"- The ingested cost sheet sets merchandise margin at {percent(costs['gross_margin_on_goods'] * 100)}, "
        f"packaging at INR {money(costs['packaging_cost_per_order'])} per delivery, and fixed night service at "
        f"INR {money(costs['fixed_cost_per_store_night'])} per enabled store per date. "
        "Rider cost comes from the ingested schedule for the delivery's IST hour.\n"
        "- Discounted GMV is original GMV less discount. Net revenue is merchandise margin on discounted GMV "
        "plus delivery fees. Refund amount and net GMV are retained separately from the official margin calculation.\n"
        "- Variable contribution is net revenue less rider and packaging costs. Final contribution also subtracts "
        "night store costs. An occupied store-night shares its fixed cost across all its deliveries, including both experiment groups. "
        "Allocations balance exactly at 12 decimal places.\n"
        "- Per-order figures divide aggregate totals by delivered orders. Contribution as a share of GMV uses original GMV.",
        "## Post-launch night versus day waterfall",
        "Financial values are in INR except counts and percentages.",
        table(["Metric", "Night", "Day"],
              [(label, waterfall_value(night, key), waterfall_value(day, key)) for label, key in waterfall_metrics]),
        "## City profitability ranking",
        "Cities are ordered by final night contribution per delivery. Amounts are in INR.",
        table(["City", "Night orders", "GMV", "Variable CM", "Fixed cost", "Final CM", "CM per order"], [
            (r["city"], f"{r['delivered_orders']:,}", money(r["total_gmv"]), money(r["total_variable_cm"]),
             money(r["total_fixed_store_cost"]), money(r["total_contribution_margin"]),
             money(r["contribution_margin_per_order"])) for r in cities
        ]),
        "## Hourly profitability",
        "All 24 IST hours are shown. Idle store-night costs appear in a separate blank-hour bucket when present. "
        "The hourly CSV includes both the overall and city breakdowns. Amounts are in INR.",
        table(["IST hour", "Delivered orders", "Net revenue", "Variable CM", "Allocated fixed", "Unallocated fixed",
               "Final CM", "CM per order"], [
            (f"{r['order_hour']:02d}:00" if r["order_hour"] is not None else "Unallocated night",
             f"{r['delivered_orders']:,}", money(r["total_net_revenue"]), money(r["total_variable_cm"]),
             money(r["total_allocated_store_cost"]), money(r["total_unallocated_store_cost"]),
             money(r["total_contribution_margin"]), money(r["contribution_margin_per_order"])) for r in hours
        ]),
        "## Night store performance",
        table(["City", "Store", "Orders", "Variable CM", "Fixed cost", "Final CM", "CM per order"], [
            (r["city"], r["store_id"], f"{r['delivered_orders']:,}", money(r["total_variable_cm"]),
             money(r["total_fixed_store_cost"]), money(r["total_contribution_margin"]),
             money(r["contribution_margin_per_order"])) for r in stores
        ]),
        "## Fixed store cost reconciliation",
        f"The calendar covers {calendar['first_date']} through {calendar['last_date']}, inclusive. "
        f"{calendar['enabled_stores']:,} enabled stores × {calendar['operating_dates']:,} dates "
        f"= {calendar['store_nights']:,} store-nights.",
        table(["Cost component", "Store-nights", "INR"], [
            ("Occupied nights, allocated to deliveries", f"{calendar['store_nights'] - calendar['idle_nights']:,}",
             money(calendar["occupied_fixed"])),
            ("Idle nights, retained separately", f"{calendar['idle_nights']:,}", money(calendar["idle_fixed"])),
            ("Complete calendar", f"{calendar['store_nights']:,}", money(calendar["total_fixed"])),
        ]),
        "An idle night keeps its full fixed cost. Its contribution equals the negative fixed cost and its per-order metrics are undefined.",
        "## Night break-even",
        "Break-even volume divides fixed cost per store-night by average variable contribution per delivery. "
        "The minimum whole-order target rounds that threshold up. Required growth uses the continuous threshold "
        "and assumes average variable contribution stays constant as demand changes. A loss-making cohort "
        "with nonpositive variable contribution cannot break even through more volume. The fixed cost reduction "
        "column shows the current shortfall, which can exceed the available fixed cost.",
        table(["Scope", "Store-nights", "Orders per night", "Variable CM per order", "Break-even orders per night",
               "Whole orders", "Growth needed", "CM surplus or shortfall", "Fixed reduction needed",
               "Profitable nights"], [
            (r["store_id"] or r["city"] or r["scope"], f"{r['enabled_store_nights']:,}",
             money(r["current_orders_per_store_night"]), money(r["avg_variable_cm_per_order"]),
             money(r["break_even_orders_per_store_night"]),
             f"{r['min_whole_orders_per_store_night']:,.0f}" if r["min_whole_orders_per_store_night"] is not None else "—",
             percent(r["demand_growth_pct_required"]), money(r["current_contribution_surplus_or_shortfall"]),
             money(r["fixed_cost_reduction_required"]),
             f"{r['profitable_store_nights']:,} ({percent(r['profitable_store_nights_pct'])})") for r in break_even
        ]),
        f"Overall, observed night demand averaged {money(overall['current_orders_per_store_night'])} deliveries "
        f"per store-night and {money(overall['avg_variable_cm_per_order'])} INR variable contribution per delivery.",
        "## Hypothetical night demand sensitivity",
        "These scenarios hold average variable contribution per order and total fixed costs constant. "
        "Projected volume is expressed in order-equivalents and can be fractional.",
        table(["Demand increase", "Projected orders", "Projected CM (INR)", "Projected CM per order (INR)"], [
            (f"+{r['growth_pct']}%", money(r["projected_orders"]), money(r["projected_contribution_margin"]),
             money(r["projected_cm_per_order"])) for r in scenarios
        ]),
        "## Validation outcomes",
        f"All {len(cleaning_checks)} cleaning checks passed before the {len(checks)} unit economics checks.",
        table(["Check", "Violations", "Result"], [(name, count, "PASS") for name, count in checks]),
        "## Limitations",
        "- Costs follow the provided schedule and the store dimension snapshot. The source does not provide "
        "actual nightly operating expenses or changes in store eligibility.\n"
        "- The sensitivity assumes an unchanged mix of stores, prices, promotions, riding costs and orders. "
        "Demand changes could alter variable margins or store capacity.\n"
        "- The official margin formula excludes refunds. The reports retain refund amounts and net GMV "
        "for separate reconciliation.",
    ]) + "\n"
