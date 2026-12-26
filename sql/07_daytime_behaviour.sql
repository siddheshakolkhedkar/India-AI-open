-- Read-only bonus analysis. All customer-grain intermediates are temporary.
CREATE OR REPLACE TEMP TABLE daytime_order_facts AS
SELECT o.customer_id, o.week_number, o.week_start, o.is_post_launch, o.is_night,
    o.gmv, e.variable_cm
FROM clean.orders o
LEFT JOIN analytics.order_economics e USING (order_id);

CREATE OR REPLACE TEMP TABLE daytime_customer_weeks AS
SELECT f.customer_id, f.week_number, f.is_post_launch,
    count(*) AS total_orders,
    count(*) FILTER (WHERE NOT f.is_night) AS day_orders,
    count(*) FILTER (WHERE f.is_night) AS night_orders,
    coalesce(sum(f.gmv) FILTER (WHERE NOT f.is_night), 0) AS day_gmv,
    coalesce(sum(f.variable_cm) FILTER (WHERE NOT f.is_night), 0) AS day_variable_cm
FROM daytime_order_facts f
JOIN analytics.experiment_users u USING (customer_id)
GROUP BY f.customer_id, f.week_number, f.is_post_launch;

CREATE OR REPLACE TEMP TABLE daytime_customers AS
WITH periods AS (
    SELECT customer_id,
        sum(day_orders) FILTER (WHERE NOT is_post_launch) AS pre_day_orders,
        sum(day_orders) FILTER (WHERE is_post_launch) AS post_day_orders,
        sum(day_gmv) FILTER (WHERE NOT is_post_launch) AS pre_day_gmv,
        sum(day_gmv) FILTER (WHERE is_post_launch) AS post_day_gmv,
        sum(day_variable_cm) FILTER (WHERE NOT is_post_launch) AS pre_day_variable_cm,
        sum(day_variable_cm) FILTER (WHERE is_post_launch) AS post_day_variable_cm,
        sum(total_orders) FILTER (WHERE NOT is_post_launch) AS pre_total_orders,
        sum(total_orders) FILTER (WHERE is_post_launch) AS post_total_orders,
        sum(night_orders) FILTER (WHERE is_post_launch) AS post_night_orders,
        -- Linear slope on pre weeks 1–8, including implicit zero-order weeks.
        -- The centered week index has mean zero and sum of squares 42.
        sum((week_number - 4.5) * day_orders) FILTER (WHERE NOT is_post_launch) / 42.0 AS pre_day_slope
    FROM daytime_customer_weeks GROUP BY customer_id
)
SELECT u.customer_id, u.experiment_group, u.city, u.customer_tenure_days_at_launch,
    u.pre_active_flag, u.pre_active_weeks, u.pre_order_count, u.pre_gmv,
    coalesce(COLUMNS(p.* EXCLUDE (customer_id)), 0),
    coalesce(pre_day_orders > 0, false) AS pre_day_active,
    coalesce(post_day_orders > 0, false) AS post_day_active,
    coalesce(post_night_orders > 0, false) AS night_adopter
FROM analytics.experiment_users u
LEFT JOIN periods p USING (customer_id);

-- Export weekly group totals with the full and constant adoption-group denominator.
CREATE OR REPLACE TEMP VIEW daytime_weekly AS
WITH totals AS (
    SELECT c.night_adopter, w.week_number, sum(w.day_orders)::BIGINT AS orders
    FROM daytime_customer_weeks w JOIN daytime_customers c USING (customer_id)
    GROUP BY c.night_adopter, w.week_number
), calendar AS (
    SELECT DISTINCT week_number, week_start, is_post_launch FROM daytime_order_facts
), cohorts AS (
    SELECT night_adopter, count(*) AS customers FROM daytime_customers GROUP BY night_adopter
)
SELECT c.night_adopter, w.week_number, w.week_start, w.is_post_launch, c.customers,
    coalesce(t.orders, 0) AS day_orders, coalesce(t.orders, 0) / c.customers AS orders_per_customer
FROM cohorts c CROSS JOIN calendar w
LEFT JOIN totals t USING (night_adopter, week_number);
