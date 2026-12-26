-- Q1 Cleaned delivered orders across the complete dataset
SELECT count(*) AS delivered_orders
FROM clean.orders;

-- Q2 Post-launch net GMV by canonical city
WITH city_totals AS (
    SELECT city, count(*) AS delivered_orders, sum(gmv) AS gmv_inr,
        sum(refund_amount) AS refunds_inr,
        sum(gmv) - sum(refund_amount) AS net_gmv_inr
    FROM clean.orders
    WHERE is_post_launch
    GROUP BY city
)
SELECT rank() OVER (ORDER BY net_gmv_inr DESC) AS city_rank, *
FROM city_totals
ORDER BY city_rank, city;

-- Q3 Share of post-launch deliveries at night
SELECT count(*) FILTER (WHERE is_night) AS night_orders,
    count(*) AS delivered_orders,
    100.0 * count(*) FILTER (WHERE is_night) / nullif(count(*), 0) AS night_share_pct
FROM clean.orders
WHERE is_post_launch;

-- Q4 Average original GMV per delivered order
SELECT time_band, count(*) AS delivered_orders, sum(gmv) AS gmv_inr,
    sum(gmv) / nullif(count(*), 0) AS average_order_value_inr
FROM clean.orders
WHERE is_post_launch
GROUP BY time_band
ORDER BY time_band DESC;

-- Q5 Orders delivered within the promised minutes, including equality
SELECT time_band, count(*) AS delivered_orders,
    count(*) FILTER (WHERE delivered_minutes <= promised_minutes) AS on_time_orders,
    100.0 * count(*) FILTER (WHERE delivered_minutes <= promised_minutes)
        / nullif(count(*), 0) AS on_time_pct
FROM clean.orders
WHERE is_post_launch
GROUP BY time_band
ORDER BY time_band DESC;

-- Q6 Contribution per delivery using the Phase 4 complete store-night calendar
SELECT time_band, delivered_orders, total_variable_cm AS variable_cm_inr,
    total_fixed_store_cost AS fixed_store_cost_inr,
    total_unallocated_store_cost AS idle_fixed_store_cost_inr,
    total_contribution_margin AS total_contribution_margin_inr,
    total_contribution_margin / nullif(delivered_orders, 0) AS contribution_per_order_inr
FROM analytics.post_launch_time_band
ORDER BY time_band DESC;

-- Q7 Lowest unrounded contribution per night delivery
SELECT city, delivered_orders AS night_orders,
    total_contribution_margin AS total_contribution_margin_inr,
    total_contribution_margin / nullif(delivered_orders, 0) AS contribution_per_order_inr
FROM analytics.city_time_band
WHERE time_band = 'Night' AND delivered_orders > 0
ORDER BY contribution_per_order_inr ASC, city
LIMIT 1;

-- Q8 Night repeat customers among customers with at least one night delivery
WITH customer_orders AS (
    SELECT customer_id, count(*) AS night_orders
    FROM clean.orders
    WHERE is_post_launch AND is_night
    GROUP BY customer_id
)
SELECT count(*) FILTER (WHERE night_orders >= 2) AS repeat_customers,
    count(*) AS night_customers,
    100.0 * count(*) FILTER (WHERE night_orders >= 2) / nullif(count(*), 0) AS repeat_rate_pct
FROM customer_orders;

-- Q9 Refund GMV as a percentage of original GMV in the delivery's time band
SELECT time_band, sum(refund_amount) AS refunds_inr, sum(gmv) AS gmv_inr,
    100.0 * sum(refund_amount) / nullif(sum(gmv), 0) AS refund_rate_pct
FROM clean.orders
WHERE is_post_launch
GROUP BY time_band
ORDER BY time_band DESC;

-- Q10 Raw excess rows under the validated Phase 3 transaction identity
-- Phase 3 validates equivalent repeated payloads, then keeps one row per order_id and status.
WITH identity_counts AS (
    SELECT order_id, status, count(*) AS input_rows
    FROM raw.orders
    GROUP BY order_id, status
)
SELECT coalesce(sum(input_rows), 0) AS raw_transaction_rows,
    count(*) AS deduplicated_transaction_rows,
    coalesce(sum(input_rows - 1), 0) AS excess_duplicate_rows
FROM identity_counts;

-- Q11 Count all original raw rows with the observed UTC Z representation
SELECT count(*) AS raw_transaction_rows,
    count(*) FILTER (
        WHERE regexp_full_match(created_at, '[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}([.][0-9]{1,6})?Z')
          AND try_cast(created_at AS TIMESTAMPTZ) IS NOT NULL
    ) AS utc_transaction_rows
FROM raw.orders;

-- Q12 Night deliveries per assigned user and relative lift vs. control
WITH customer_orders AS (
    SELECT customer_id, count(*) AS night_orders
    FROM clean.orders
    WHERE is_post_launch AND is_night
    GROUP BY customer_id
), groups AS (
    SELECT a.experiment_group, count(*) AS assigned_users,
        count(*) FILTER (WHERE o.customer_id IS NULL) AS assigned_users_without_night_orders,
        coalesce(sum(o.night_orders), 0) AS night_orders
    FROM clean.experiment_assignment a
    LEFT JOIN customer_orders o USING (customer_id)
    GROUP BY a.experiment_group
), rates AS (
    SELECT *, night_orders / nullif(assigned_users, 0) AS orders_per_assigned_user
    FROM groups
)
SELECT e.*,
    CASE WHEN e.experiment_group = 'free_delivery' THEN
        100.0 * (e.orders_per_assigned_user - c.orders_per_assigned_user)
            / nullif(c.orders_per_assigned_user, 0)
    END AS lift_pct
FROM rates e
LEFT JOIN rates c ON c.experiment_group = 'control'
ORDER BY e.experiment_group DESC;
