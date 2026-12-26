-- Execute after cleaning and its validations, within the pipeline transaction.
CREATE OR REPLACE TEMP TABLE phase4_cost_parameters AS
SELECT try_cast(gross_margin_on_goods::VARCHAR AS DECIMAL(12, 8)) AS gross_margin_on_goods,
    try_cast(packaging_cost_per_order::VARCHAR AS DECIMAL(18, 6)) AS packaging_cost_per_order,
    try_cast(night_store_cost_per_store_per_night_inr::VARCHAR AS DECIMAL(18, 6)) AS fixed_cost_per_store_night
FROM raw.cost_sheet;

CREATE OR REPLACE TEMP TABLE phase4_rider_costs AS
SELECT CASE WHEN regexp_full_match(trim(hour), '[0-9]+') THEN try_cast(hour AS TINYINT) END AS order_hour,
    try_cast(rider_cost_per_order AS DECIMAL(18, 6)) AS rider_cost
FROM raw.rider_costs;

CREATE OR REPLACE TEMP TABLE phase4_cost_checks AS
SELECT 'Cost sheet has exactly one valid configuration row' AS check_name,
    abs(count(*) - 1) + count(*) FILTER (WHERE gross_margin_on_goods IS NULL
        OR gross_margin_on_goods NOT BETWEEN 0 AND 1 OR packaging_cost_per_order IS NULL
        OR packaging_cost_per_order < 0 OR fixed_cost_per_store_night IS NULL
        OR fixed_cost_per_store_night < 0) AS violations
FROM phase4_cost_parameters
UNION ALL
SELECT 'Raw rider costs cover each IST hour exactly once with valid costs',
    abs(count(*) - 24) + 24 - count(DISTINCT order_hour) FILTER (
        WHERE order_hour BETWEEN 0 AND 23 AND rider_cost >= 0
    )
FROM phase4_rider_costs;

SELECT CASE WHEN count(*) > 0 THEN error(
    'Invalid cost configuration: ' || string_agg(check_name || ' (' || violations || ')', ', ' ORDER BY check_name)
) END
FROM phase4_cost_checks WHERE violations <> 0;

CREATE OR REPLACE TEMP TABLE phase4_variable_economics AS
WITH revenue AS (
    SELECT o.*, p.gross_margin_on_goods, r.rider_cost, p.packaging_cost_per_order AS packaging_cost,
        o.gmv - o.discount AS discounted_gmv,
        p.gross_margin_on_goods * (o.gmv - o.discount) AS merchandise_margin
    FROM clean.orders o
    CROSS JOIN phase4_cost_parameters p
    JOIN phase4_rider_costs r USING (order_hour)
), variable AS (
    SELECT *, merchandise_margin + delivery_fee AS net_revenue,
        rider_cost + packaging_cost AS variable_cost
    FROM revenue
)
SELECT *, net_revenue - variable_cost AS variable_cm
FROM variable;

CREATE OR REPLACE TABLE analytics.store_night_economics AS
WITH dates AS (
    SELECT day::DATE AS operating_date
    FROM generate_series(
        phase3_launch()::DATE, (SELECT max(order_date) FROM clean.orders), INTERVAL '1 day'
    ) dates(day)
), night_orders AS (
    SELECT store_id, order_date, count(*) AS night_orders,
        sum(gmv) AS total_gmv, sum(refund_amount) AS total_refund_amount, sum(net_gmv) AS total_net_gmv,
        sum(discount) AS total_discount, sum(delivery_fee) AS total_delivery_fee,
        sum(merchandise_margin) AS total_merchandise_margin, sum(net_revenue) AS total_net_revenue,
        sum(rider_cost) AS total_rider_cost, sum(packaging_cost) AS total_packaging_cost,
        sum(variable_cost) AS total_variable_cost, sum(variable_cm) AS total_variable_cm
    FROM phase4_variable_economics
    WHERE is_post_launch AND is_night
    GROUP BY store_id, order_date
), calendar AS (
    SELECT s.city, s.store_id, d.operating_date, date_trunc('week', d.operating_date)::DATE AS week_start,
        coalesce(n.night_orders, 0) AS night_orders, coalesce(n.total_gmv, 0) AS total_gmv,
        coalesce(n.total_refund_amount, 0) AS total_refund_amount, coalesce(n.total_net_gmv, 0) AS total_net_gmv,
        coalesce(n.total_discount, 0) AS total_discount, coalesce(n.total_delivery_fee, 0) AS total_delivery_fee,
        coalesce(n.total_merchandise_margin, 0) AS total_merchandise_margin,
        coalesce(n.total_net_revenue, 0) AS total_net_revenue, coalesce(n.total_rider_cost, 0) AS total_rider_cost,
        coalesce(n.total_packaging_cost, 0) AS total_packaging_cost, coalesce(n.total_variable_cost, 0) AS total_variable_cost,
        coalesce(n.total_variable_cm, 0) AS total_variable_cm, p.fixed_cost_per_store_night AS fixed_store_cost
    FROM clean.stores s
    CROSS JOIN dates d
    CROSS JOIN phase4_cost_parameters p
    LEFT JOIN night_orders n ON n.store_id = s.store_id AND n.order_date = d.operating_date
    WHERE s.night_enabled
)
SELECT *, total_variable_cm - fixed_store_cost AS total_contribution_margin,
    fixed_store_cost / nullif(night_orders, 0) AS fixed_cost_per_order,
    (total_variable_cm - fixed_store_cost) / nullif(night_orders, 0) AS contribution_margin_per_order,
    night_orders = 0 AS zero_order_flag
FROM calendar;

CREATE OR REPLACE TABLE analytics.order_economics AS
WITH night_shares AS (
    SELECT e.order_id, n.night_orders,
        (n.fixed_store_cost::DECIMAL(30, 6) * 1000000000000::DECIMAL(13, 0))::HUGEINT AS fixed_units,
        row_number() OVER (PARTITION BY e.store_id, e.order_date ORDER BY e.order_id) AS position
    FROM phase4_variable_economics e
    JOIN analytics.store_night_economics n ON n.store_id = e.store_id AND n.operating_date = e.order_date
    WHERE e.is_post_launch AND e.is_night
), allocations AS (
    -- Split 10^-12 INR units evenly and distribute the residual units by order ID.
    -- This preserves exact store-night totals through every subsequent rollup.
    SELECT order_id,
        ((fixed_units // nullif(night_orders, 0) + (position <= fixed_units % nullif(night_orders, 0))::INTEGER)
            ::DECIMAL(30, 0) * 0.000000000001::DECIMAL(13, 12))::DECIMAL(30, 12) AS allocated_store_cost
    FROM night_shares
), assigned AS (
    SELECT e.*, coalesce(a.allocated_store_cost, 0) AS allocated_store_cost
    FROM phase4_variable_economics e LEFT JOIN allocations a USING (order_id)
)
SELECT *, variable_cm - allocated_store_cost AS contribution_margin
FROM assigned;

CREATE OR REPLACE TABLE analytics.economics_summary AS
WITH components AS (
    SELECT is_post_launch, time_band, city, store_id, week_start, order_hour, 1 AS delivered_orders,
        gmv, refund_amount, net_gmv, discount, delivery_fee, merchandise_margin, net_revenue,
        rider_cost, packaging_cost, variable_cost, variable_cm, allocated_store_cost, 0 AS unallocated_store_cost
    FROM analytics.order_economics
    UNION ALL BY NAME
    -- Idle store-night costs have a city, store and week, but no defensible hour.
    SELECT true AS is_post_launch, 'Night' AS time_band, city, store_id, week_start,
        fixed_store_cost AS unallocated_store_cost
    FROM analytics.store_night_economics WHERE zero_order_flag
), rollup AS (
    SELECT CASE
            WHEN grouping(store_id) = 0 THEN 'store'
            WHEN grouping(week_start) = 0 THEN 'week'
            WHEN grouping(order_hour) = 0 AND grouping(city) = 0 THEN 'city_hour'
            WHEN grouping(order_hour) = 0 THEN 'hour'
            WHEN grouping(city) = 0 THEN 'city'
            ELSE 'overall'
        END AS grain,
        is_post_launch, time_band, city, store_id, week_start, order_hour,
        sum(delivered_orders) AS delivered_orders, sum(gmv) AS total_gmv,
        sum(refund_amount) AS total_refund_amount, sum(net_gmv) AS total_net_gmv,
        sum(discount) AS total_discount, sum(delivery_fee) AS total_delivery_fee,
        sum(merchandise_margin) AS total_merchandise_margin, sum(net_revenue) AS total_net_revenue,
        sum(rider_cost) AS total_rider_cost, sum(packaging_cost) AS total_packaging_cost,
        sum(variable_cost) AS total_variable_cost, sum(variable_cm) AS total_variable_cm,
        sum(allocated_store_cost) AS total_allocated_store_cost, sum(unallocated_store_cost) AS total_unallocated_store_cost
    FROM components
    GROUP BY is_post_launch, GROUPING SETS (
        (time_band), (city, time_band), (order_hour), (city, order_hour),
        (week_start, time_band), (city, store_id, time_band)
    )
), expected_keys AS (
    SELECT 'hour' AS grain, true AS is_post_launch, hour::TINYINT AS order_hour
    FROM range(24) h(hour)
    UNION ALL BY NAME
    SELECT 'city_hour' AS grain, true AS is_post_launch, city, hour::TINYINT AS order_hour
    FROM (SELECT DISTINCT city FROM clean.stores) CROSS JOIN range(24) h(hour)
    UNION ALL BY NAME
    SELECT 'week' AS grain, is_post_launch, week_start, time_band
    FROM (SELECT DISTINCT is_post_launch, week_start FROM clean.orders)
    CROSS JOIN (VALUES ('Night'), ('Day')) b(time_band)
), filled AS (
    SELECT * FROM rollup
    UNION ALL BY NAME
    SELECT k.* FROM expected_keys k
    WHERE NOT EXISTS (
        SELECT 1 FROM rollup r WHERE r.grain = k.grain AND r.is_post_launch = k.is_post_launch
            AND r.city IS NOT DISTINCT FROM k.city AND r.week_start IS NOT DISTINCT FROM k.week_start
            AND r.order_hour IS NOT DISTINCT FROM k.order_hour AND r.time_band IS NOT DISTINCT FROM k.time_band
    )
), totals AS (
    SELECT grain, is_post_launch, city, store_id, week_start, order_hour,
        CASE WHEN grain IN ('hour', 'city_hour') THEN
            CASE WHEN order_hour IS NULL THEN 'Unallocated night'
                 WHEN order_hour BETWEEN 0 AND 3 THEN 'Night' ELSE 'Day' END
            ELSE time_band END AS time_band,
        coalesce(delivered_orders, 0) AS delivered_orders,
        coalesce(COLUMNS('^total_'), 0)
    FROM filled
), contribution AS (
    SELECT *, total_allocated_store_cost + total_unallocated_store_cost AS total_fixed_store_cost,
        total_variable_cm - total_allocated_store_cost - total_unallocated_store_cost AS total_contribution_margin
    FROM totals
)
SELECT *, total_gmv / nullif(delivered_orders, 0) AS average_order_value,
    total_net_revenue / nullif(delivered_orders, 0) AS net_revenue_per_order,
    total_rider_cost / nullif(delivered_orders, 0) AS rider_cost_per_order,
    total_fixed_store_cost / nullif(delivered_orders, 0) AS fixed_cost_per_order,
    total_variable_cm / nullif(delivered_orders, 0) AS variable_cm_per_order,
    total_contribution_margin / nullif(delivered_orders, 0) AS contribution_margin_per_order,
    100 * total_contribution_margin / nullif(total_gmv, 0) AS contribution_margin_pct_of_gmv
FROM contribution;

CREATE OR REPLACE VIEW analytics.post_launch_time_band AS
SELECT * EXCLUDE (grain, is_post_launch, city, store_id, week_start, order_hour)
FROM analytics.economics_summary WHERE grain = 'overall' AND is_post_launch;

CREATE OR REPLACE VIEW analytics.city_time_band AS
SELECT * EXCLUDE (grain, is_post_launch, store_id, week_start, order_hour)
FROM analytics.economics_summary WHERE grain = 'city' AND is_post_launch;

CREATE OR REPLACE VIEW analytics.hourly_economics AS
SELECT * EXCLUDE (grain, is_post_launch, city, store_id, week_start)
FROM analytics.economics_summary WHERE grain = 'hour' AND is_post_launch;

CREATE OR REPLACE VIEW analytics.city_hour_economics AS
SELECT * EXCLUDE (grain, is_post_launch, store_id, week_start)
FROM analytics.economics_summary WHERE grain = 'city_hour' AND is_post_launch;

CREATE OR REPLACE VIEW analytics.weekly_time_band AS
SELECT * EXCLUDE (grain, city, store_id, order_hour)
FROM analytics.economics_summary WHERE grain = 'week';

CREATE OR REPLACE VIEW analytics.night_store_summary AS
SELECT * EXCLUDE (grain, is_post_launch, week_start, order_hour, time_band)
FROM analytics.economics_summary WHERE grain = 'store' AND is_post_launch AND time_band = 'Night';

CREATE OR REPLACE VIEW analytics.night_break_even AS
WITH totals AS (
    SELECT CASE WHEN grouping(store_id) = 0 THEN 'Store'
            WHEN grouping(city) = 0 THEN 'City' ELSE 'Overall' END AS scope,
        city, store_id, count(*) AS enabled_store_nights, sum(night_orders) AS delivered_orders,
        sum(fixed_store_cost) AS total_fixed_store_cost, sum(total_variable_cm) AS total_variable_cm,
        sum(total_contribution_margin) AS current_contribution_surplus_or_shortfall,
        count(*) FILTER (WHERE total_contribution_margin > 0) AS profitable_store_nights,
        count(*) FILTER (WHERE zero_order_flag) AS zero_order_store_nights
    FROM analytics.store_night_economics GROUP BY GROUPING SETS ((), (city), (city, store_id))
), averages AS (
    SELECT *, delivered_orders / nullif(enabled_store_nights, 0) AS current_orders_per_store_night,
        total_fixed_store_cost / nullif(enabled_store_nights, 0) AS fixed_cost_per_store_night,
        total_variable_cm / nullif(delivered_orders, 0) AS avg_variable_cm_per_order
    FROM totals
), thresholds AS (
    SELECT *, CASE WHEN avg_variable_cm_per_order > 0
        THEN fixed_cost_per_store_night / avg_variable_cm_per_order END AS break_even_orders_per_store_night,
        CASE WHEN delivered_orders = 0 THEN 'No observed demand'
             WHEN avg_variable_cm_per_order <= 0 THEN 'Volume alone cannot reach break-even'
             ELSE 'Positive variable contribution' END AS break_even_status
    FROM averages
)
SELECT *, ceil(break_even_orders_per_store_night) AS min_whole_orders_per_store_night,
    CASE WHEN current_contribution_surplus_or_shortfall >= 0 AND enabled_store_nights > 0 THEN 0
        WHEN avg_variable_cm_per_order > 0 AND current_orders_per_store_night > 0 THEN
            100 * (break_even_orders_per_store_night / current_orders_per_store_night - 1)
    END AS demand_growth_pct_required,
    greatest(-current_contribution_surplus_or_shortfall, 0) AS fixed_cost_reduction_required,
    100 * greatest(-current_contribution_surplus_or_shortfall, 0) / nullif(total_fixed_store_cost, 0)
        AS fixed_cost_reduction_pct_required,
    -current_contribution_surplus_or_shortfall > total_fixed_store_cost AS fixed_cost_reduction_alone_infeasible,
    100 * profitable_store_nights / nullif(enabled_store_nights, 0) AS profitable_store_nights_pct
FROM thresholds;

CREATE OR REPLACE VIEW analytics.night_demand_sensitivity AS
WITH scenarios AS (
    SELECT growth_pct, 1 + growth_pct * 0.01::DECIMAL(3, 2) AS demand_multiplier
    FROM (VALUES (0), (10), (20), (30), (40), (50), (75), (100)) s(growth_pct)
), projections AS (
    SELECT s.growth_pct, b.delivered_orders * s.demand_multiplier AS projected_orders,
        b.total_variable_cm * s.demand_multiplier AS projected_variable_cm, b.total_fixed_store_cost
    FROM scenarios s CROSS JOIN analytics.night_break_even b WHERE b.scope = 'Overall'
)
SELECT *, projected_variable_cm - total_fixed_store_cost AS projected_contribution_margin,
    (projected_variable_cm - total_fixed_store_cost) / nullif(projected_orders, 0) AS projected_cm_per_order
FROM projections;
