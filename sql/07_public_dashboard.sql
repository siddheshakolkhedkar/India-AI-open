-- Build release aggregates on a read-only connection. Intermediate rows stay in DuckDB.
CREATE TEMP TABLE public_operations AS
SELECT city, week_number, week_start, time_band, experiment_group, is_post_launch,
    count(*)::INTEGER AS delivered_orders, count(*) FILTER (WHERE is_on_time)::INTEGER AS on_time_orders,
    sum(gmv) AS gmv, sum(net_gmv) AS net_gmv, sum(refund_amount) AS refund_amount, sum(discount) AS discount,
    sum(delivery_fee) AS delivery_fee, sum(net_revenue) AS net_revenue, sum(rider_cost) AS rider_cost,
    sum(packaging_cost) AS packaging_cost, sum(variable_cm) AS variable_cm,
    sum(allocated_store_cost) AS allocated_store_cost, sum(contribution_margin) AS allocated_contribution
FROM analytics.order_economics GROUP BY ALL;

CREATE TEMP TABLE public_store_weeks AS
WITH anchor AS (SELECT min(week_start - 7 * (week_number - 1)) AS first_week FROM clean.orders)
SELECT city, (date_diff('week', first_week, week_start) + 1)::INTEGER AS week_number,
    coalesce(sum(fixed_store_cost) FILTER (WHERE zero_order_flag), 0) AS fixed_store_cost,
    coalesce(bool_or(zero_order_flag), false) AS zero_order_flag
FROM analytics.store_night_economics CROSS JOIN anchor GROUP BY city, week_number;

-- Count both bands together separately. A customer may be active in both bands.
-- City and arm partitions are disjoint, checked by the exporter before summing across them.
CREATE TEMP TABLE public_customer_ranges AS
WITH customers AS (
    SELECT customer_id, city, experiment_group FROM analytics.order_economics GROUP BY ALL
), weeks AS (
    SELECT week::INTEGER AS week_number
    FROM generate_series(
        (SELECT min(week_number) - 1 FROM public_operations),
        (SELECT max(week_number) FROM public_operations)
    ) AS w(week)
), customer_weeks AS (
    SELECT customer_id, week_number, count(*) FILTER (WHERE is_night) AS nights,
        count(*) FILTER (WHERE NOT is_night) AS days
    FROM analytics.order_economics GROUP BY customer_id, week_number
), prefix AS (
    SELECT c.*, w.week_number,
        sum(coalesce(nights, 0)) OVER history AS nights,
        sum(coalesce(days, 0)) OVER history AS days
    FROM customers c CROSS JOIN weeks w
    LEFT JOIN customer_weeks USING (customer_id, week_number)
    WINDOW history AS (PARTITION BY customer_id ORDER BY week_number ROWS UNBOUNDED PRECEDING)
), range_counts AS (
    SELECT hi.city, hi.experiment_group, lo.week_number + 1 AS week_from, hi.week_number AS week_to,
        count(*) FILTER (WHERE hi.nights > lo.nights)::INTEGER AS night_active,
        count(*) FILTER (WHERE hi.nights - lo.nights > 1)::INTEGER AS night_repeat,
        count(*) FILTER (WHERE hi.days > lo.days)::INTEGER AS day_active,
        count(*) FILTER (WHERE hi.days - lo.days > 1)::INTEGER AS day_repeat,
        count(*) FILTER (WHERE hi.days + hi.nights > lo.days + lo.nights)::INTEGER AS all_active,
        count(*) FILTER (WHERE hi.days + hi.nights - lo.days - lo.nights > 1)::INTEGER AS all_repeat
    FROM prefix lo JOIN prefix hi ON lo.customer_id = hi.customer_id AND lo.week_number < hi.week_number
    GROUP BY hi.city, hi.experiment_group, week_from, week_to
)
SELECT city, experiment_group, week_from, week_to, time_band, distinct_customers, repeat_customers
FROM range_counts CROSS JOIN LATERAL (VALUES
    ('Night', night_active, night_repeat), ('Day', day_active, day_repeat), ('All', all_active, all_repeat)
) counts(time_band, distinct_customers, repeat_customers);
