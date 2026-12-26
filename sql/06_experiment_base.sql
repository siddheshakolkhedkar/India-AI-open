-- Dates are local IST. The eight post-launch weeks begin on the launch Monday.
CREATE OR REPLACE TEMP MACRO phase6_launch() AS TIMESTAMP '2026-09-28 00:00:00';

CREATE OR REPLACE TEMP TABLE phase6_pre_customer AS
WITH known_refunds AS (
    SELECT original_order_id, sum(refund_amount) AS refund_amount
    FROM clean.refunds WHERE created_at_ist < phase6_launch()
    GROUP BY original_order_id
)
SELECT o.customer_id, count(*) AS pre_order_count, sum(o.gmv) AS pre_gmv,
    sum(o.gmv - coalesce(r.refund_amount, 0)) AS pre_net_gmv,
    sum(o.gmv) / count(*) AS pre_aov,
    count(DISTINCT o.week_start) AS pre_active_weeks,
    date_diff('day', max(o.order_date), phase6_launch()::DATE) AS pre_days_since_last_order
FROM clean.orders o
LEFT JOIN known_refunds r ON r.original_order_id = o.order_id
WHERE o.created_at_ist < phase6_launch()
GROUP BY o.customer_id;

CREATE OR REPLACE TEMP TABLE phase6_post_week AS
SELECT customer_id, post_launch_week,
    count(*) FILTER (WHERE is_night) AS night_order_count,
    sum(gmv) FILTER (WHERE is_night) AS night_gmv,
    sum(net_gmv) FILTER (WHERE is_night) AS night_net_gmv,
    sum(discount) FILTER (WHERE is_night) AS night_discount,
    sum(delivery_fee) FILTER (WHERE is_night) AS night_delivery_fees,
    sum(net_revenue) FILTER (WHERE is_night) AS night_net_revenue,
    sum(rider_cost) FILTER (WHERE is_night) AS night_rider_cost,
    sum(packaging_cost) FILTER (WHERE is_night) AS night_packaging_cost,
    sum(variable_cm) FILTER (WHERE is_night) AS night_variable_cm,
    sum(allocated_store_cost) FILTER (WHERE is_night) AS night_allocated_store_cost,
    sum(contribution_margin) FILTER (WHERE is_night) AS night_allocated_final_cm,
    min(order_date) FILTER (WHERE is_night) AS night_first_order_date,
    max(order_date) FILTER (WHERE is_night) AS night_last_order_date,
    count(*) FILTER (WHERE NOT is_night) AS post_day_order_count,
    sum(gmv) FILTER (WHERE NOT is_night) AS post_day_gmv,
    sum(net_gmv) FILTER (WHERE NOT is_night) AS post_day_net_gmv,
    sum(variable_cm) FILTER (WHERE NOT is_night) AS post_day_variable_cm,
    count(*) AS post_total_order_count, sum(gmv) AS post_total_gmv,
    sum(variable_cm) AS post_total_variable_cm
FROM analytics.order_economics
WHERE is_post_launch
GROUP BY customer_id, post_launch_week;

CREATE OR REPLACE TABLE analytics.experiment_users AS
WITH post_customer AS (
    SELECT customer_id,
        sum(COLUMNS(* EXCLUDE (customer_id, post_launch_week, night_first_order_date, night_last_order_date))),
        count(*) FILTER (WHERE night_order_count > 0) AS night_active_weeks,
        min(night_first_order_date) AS night_first_order_date,
        max(night_last_order_date) AS night_last_order_date
    FROM phase6_post_week GROUP BY customer_id
)
SELECT a.customer_id, a.experiment_group, a.assigned_at, d.city, d.signup_date,
    date_diff('day', d.signup_date, phase6_launch()::DATE) AS customer_tenure_days_at_launch,
    CASE a.experiment_group WHEN 'free_delivery' THEN 1 WHEN 'control' THEN 0 END AS treatment_indicator,
    coalesce(p.pre_order_count, 0) AS pre_order_count,
    coalesce(p.pre_gmv, 0) AS pre_gmv, coalesce(p.pre_net_gmv, 0) AS pre_net_gmv,
    coalesce(p.pre_order_count, 0) > 0 AS pre_active_flag,
    p.pre_aov, coalesce(p.pre_active_weeks, 0) AS pre_active_weeks, p.pre_days_since_last_order,
    coalesce(q.night_order_count, 0) > 0 AS night_conversion_flag,
    coalesce(q.night_order_count, 0) >= 2 AS night_repeat_flag,
    coalesce(COLUMNS(q.* EXCLUDE (customer_id, night_first_order_date, night_last_order_date)), 0),
    q.night_first_order_date, q.night_last_order_date
FROM clean.experiment_assignment a
LEFT JOIN clean.customers d USING (customer_id)
LEFT JOIN phase6_pre_customer p USING (customer_id)
LEFT JOIN post_customer q USING (customer_id);

CREATE OR REPLACE TABLE analytics.experiment_user_weeks AS
SELECT a.customer_id, a.experiment_group, w.post_launch_week,
    phase6_launch()::DATE + (7 * (w.post_launch_week - 1))::INTEGER AS week_start,
    coalesce(m.night_order_count, 0) AS night_order_count,
    coalesce(m.night_order_count, 0) > 0 AS night_conversion_flag,
    coalesce(m.night_gmv, 0) AS night_gmv, coalesce(m.night_delivery_fees, 0) AS night_delivery_fees,
    coalesce(m.night_variable_cm, 0) AS night_variable_cm,
    coalesce(m.night_allocated_final_cm, 0) AS night_allocated_final_cm,
    coalesce(m.post_day_order_count, 0) AS day_order_count, coalesce(m.post_day_gmv, 0) AS day_gmv,
    coalesce(m.post_day_variable_cm, 0) AS day_variable_cm
FROM clean.experiment_assignment a
CROSS JOIN range(1, 9) w(post_launch_week)
LEFT JOIN phase6_post_week m ON a.customer_id = m.customer_id AND w.post_launch_week = m.post_launch_week;
