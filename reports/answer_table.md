# Zippto Night Owl official business answers

Launch is 28 September 2026 at 00:00 IST. Night runs from 00:00 up to 04:00 IST. Q10 and Q11 use original transaction rows. All delivery metrics use cleaned, non-test deliveries.

Refunds are linked to the original delivery using the validated terminal `-R` convention. The official contribution formula uses merchandise margin on original GMV less discounts, plus delivery fees, less rider, packaging and fixed store costs. Refunds are tracked separately. The experiment lift is descriptive. A dash represents an undefined or inapplicable value.

## Summary

| Question | Metric | Answer |
| --- | --- | --- |
| Q1 | Cleaned deliveries | 316,981 |
| Q2 | City net GMV | Bengaluru INR 32,123,771.74, Mumbai INR 29,164,027.49, Gurugram INR 17,017,372.66, Hyderabad INR 16,815,852.52 |
| Q3 | Night order share | 16.8904% |
| Q4 | Average order value | Night INR 475.08, Day INR 575.30 |
| Q5 | On-time delivery | Night 80.3122%, Day 66.5840% |
| Q6 | Contribution per order | Night INR -21.52, Day INR 97.17 |
| Q7 | Lowest city night contribution | Hyderabad INR -52.14 |
| Q8 | Night repeat rate | 85.7159% (7,687 / 8,968) |
| Q9 | Refund rate | Night 2.7188%, Day 1.8104% |
| Q10 | Excess duplicates | 3,702 |
| Q11 | Raw UTC rows | 102,224 |
| Q12 | Experiment orders and lift | free_delivery 0.746705849, control 0.650129174, lift 14.8550% |

## Answers and executed SQL

### Q1. How many **delivered orders** are there after cleaning (all 16 weeks)?

All cleaned deliveries across the 16-week dataset.

| Delivered Orders |
| --- |
| 316,981 |

```sql
-- Q1 Cleaned delivered orders across the complete dataset
SELECT count(*) AS delivered_orders
FROM clean.orders;
```

### Q2. What is the **net GMV** (GMV minus refunds) by city since launch? Rank the cities.

Original GMV less linked refunds, grouped by the original delivery city.

| City Rank | City | Delivered Orders | GMV INR | Refunds INR | Net GMV INR |
| --- | --- | --- | --- | --- | --- |
| 1 | Bengaluru | 58,749 | INR 32,768,928.70 | INR 645,156.96 | INR 32,123,771.74 |
| 2 | Mumbai | 53,326 | INR 29,750,190.00 | INR 586,162.51 | INR 29,164,027.49 |
| 3 | Gurugram | 31,009 | INR 17,351,666.92 | INR 334,294.26 | INR 17,017,372.66 |
| 4 | Hyderabad | 30,642 | INR 17,133,019.82 | INR 317,167.30 | INR 16,815,852.52 |

```sql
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
```

### Q3. What **share of orders** since launch are night orders (%)?

Night deliveries divided by all post-launch deliveries.

| Night Orders | Delivered Orders | Night Share % |
| --- | --- | --- |
| 29,343 | 173,726 | 16.8904% |

```sql
-- Q3 Share of post-launch deliveries at night
SELECT count(*) FILTER (WHERE is_night) AS night_orders,
    count(*) AS delivered_orders,
    100.0 * count(*) FILTER (WHERE is_night) / nullif(count(*), 0) AS night_share_pct
FROM clean.orders
WHERE is_post_launch;
```

### Q4. What is the **average order value** (GMV) of night orders and of day orders since launch?

Original GMV divided by delivered orders in each time band.

| Time Band | Delivered Orders | GMV INR | Average Order Value INR |
| --- | --- | --- | --- |
| Night | 29,343 | INR 13,940,154.26 | INR 475.08 |
| Day | 144,383 | INR 83,063,651.18 | INR 575.30 |

```sql
-- Q4 Average original GMV per delivered order
SELECT time_band, count(*) AS delivered_orders, sum(gmv) AS gmv_inr,
    sum(gmv) / nullif(count(*), 0) AS average_order_value_inr
FROM clean.orders
WHERE is_post_launch
GROUP BY time_band
ORDER BY time_band DESC;
```

### Q5. What is the **on-time %** (delivered within the promised minutes) for night and for day orders since launch?

Deliveries with actual minutes at or below promised minutes divided by deliveries in each time band.

| Time Band | Delivered Orders | On Time Orders | On Time % |
| --- | --- | --- | --- |
| Night | 29,343 | 23,566 | 80.3122% |
| Day | 144,383 | 96,136 | 66.5840% |

```sql
-- Q5 Orders delivered within the promised minutes, including equality
SELECT time_band, count(*) AS delivered_orders,
    count(*) FILTER (WHERE delivered_minutes <= promised_minutes) AS on_time_orders,
    100.0 * count(*) FILTER (WHERE delivered_minutes <= promised_minutes)
        / nullif(count(*), 0) AS on_time_pct
FROM clean.orders
WHERE is_post_launch
GROUP BY time_band
ORDER BY time_band DESC;
```

### Q6. What is the **contribution margin per order** for night and for day orders since launch (net revenue after discounts, minus rider cost, packaging and night store cost, including store-nights with no orders)?

Aggregate official contribution divided by deliveries in each time band. Fixed night costs include the full enabled store-night calendar.

| Time Band | Delivered Orders | Variable Cm INR | Fixed Store Cost INR | Idle Fixed Store Cost INR | Total Contribution Margin INR | Contribution Per Order INR |
| --- | --- | --- | --- | --- | --- | --- |
| Night | 29,343 | INR 1,429,286.57 | INR 2,060,800.00 | INR 0.00 | INR -631,513.43 | INR -21.52 |
| Day | 144,383 | INR 14,030,313.76 | INR 0.00 | INR 0.00 | INR 14,030,313.76 | INR 97.17 |

```sql
-- Q6 Contribution per delivery using the Phase 4 complete store-night calendar
SELECT time_band, delivered_orders, total_variable_cm AS variable_cm_inr,
    total_fixed_store_cost AS fixed_store_cost_inr,
    total_unallocated_store_cost AS idle_fixed_store_cost_inr,
    total_contribution_margin AS total_contribution_margin_inr,
    total_contribution_margin / nullif(delivered_orders, 0) AS contribution_per_order_inr
FROM analytics.post_launch_time_band
ORDER BY time_band DESC;
```

### Q7. Which **city** has the most negative contribution margin per night order?

Official night contribution divided by night deliveries in each city. The lowest unrounded value wins, with city name breaking ties.

| City | Night Orders | Total Contribution Margin INR | Contribution Per Order INR |
| --- | --- | --- | --- |
| Hyderabad | 5,061 | INR -263,896.17 | INR -52.14 |

```sql
-- Q7 Lowest unrounded contribution per night delivery
SELECT city, delivered_orders AS night_orders,
    total_contribution_margin AS total_contribution_margin_inr,
    total_contribution_margin / nullif(delivered_orders, 0) AS contribution_per_order_inr
FROM analytics.city_time_band
WHERE time_band = 'Night' AND delivered_orders > 0
ORDER BY contribution_per_order_inr ASC, city
LIMIT 1;
```

### Q8. What is the **night repeat rate**: of customers with at least one night order since launch, what % placed 2 or more?

Customers with at least two night deliveries divided by customers with at least one.

| Repeat Customers | Night Customers | Repeat Rate % |
| --- | --- | --- |
| 7,687 | 8,968 | 85.7159% |

```sql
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
```

### Q9. What is the **refund rate** (refunded GMV as % of GMV) for night and for day orders since launch?

Linked refund amount divided by original GMV in each original delivery time band.

| Time Band | Refunds INR | GMV INR | Refund Rate % |
| --- | --- | --- | --- |
| Night | INR 378,998.28 | INR 13,940,154.26 | 2.7188% |
| Day | INR 1,503,782.75 | INR 83,063,651.18 | 1.8104% |

```sql
-- Q9 Refund GMV as a percentage of original GMV in the delivery's time band
SELECT time_band, sum(refund_amount) AS refunds_inr, sum(gmv) AS gmv_inr,
    100.0 * sum(refund_amount) / nullif(sum(gmv), 0) AS refund_rate_pct
FROM clean.orders
WHERE is_post_launch
GROUP BY time_band
ORDER BY time_band DESC;
```

### Q10. How many **duplicate order rows** did you remove?

Raw rows above one per validated order ID and status, before test or status exclusions.

| Raw Transaction Rows | Deduplicated Transaction Rows | Excess Duplicate Rows |
| --- | --- | --- |
| 340,249 | 336,547 | 3,702 |

```sql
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
```

### Q11. How many **raw rows** have timestamps stamped in UTC?

Original rows carrying a valid UTC Z timestamp. All original raw rows are eligible.

| Raw Transaction Rows | UTC Transaction Rows |
| --- | --- |
| 340,249 | 102,224 |

```sql
-- Q11 Count all original raw rows with the observed UTC Z representation
SELECT count(*) AS raw_transaction_rows,
    count(*) FILTER (
        WHERE regexp_full_match(created_at, '[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}([.][0-9]{1,6})?Z')
          AND try_cast(created_at AS TIMESTAMPTZ) IS NOT NULL
    ) AS utc_transaction_rows
FROM raw.orders;
```

### Q12. Experiment: how many **night orders per assigned user** did the free-delivery group and the control group place since launch, and what is the % lift?

Night deliveries divided by all users assigned to each group, including zero-order users. Lift is the relative difference from the unrounded control rate.

| Experiment Group | Assigned Users | Assigned Users Without Night Orders | Night Orders | Orders Per Assigned User | Lift % |
| --- | --- | --- | --- | --- | --- |
| free_delivery | 21,098 | 16,556 | 15,754 | 0.746705849 | 14.8550% |
| control | 20,902 | 16,476 | 13,589 | 0.650129174 | — |

```sql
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
```

## Validation

| Check | Result |
| --- | --- |
| Q1 matches the cleaning reconciliation and audit's diagnostic non-test deliveries | PASS |
| Q10 matches cleaning's before, after and excess counts and the audit's cross-source excess | PASS |
| Q11 matches the cleaning conversion count and the raw UTC audit count | PASS |
| Q10 and Q11 independently match the original CSV identity and Z-suffix counts | PASS |
| Q1 independently matches a scan of clean deliveries | PASS |
| Q2 city ranks and net GMV match delivery-linked refunds and reconcile to the post-launch total | PASS |
| Q3 night and day volumes reconcile to all post-launch deliveries and the reported share | PASS |
| Q4 has exactly one result per time band | PASS |
| Q5 has exactly one result per time band | PASS |
| Q6 has exactly one result per time band | PASS |
| Q9 has exactly one result per time band | PASS |
| Q4 uses original GMV divided by delivered orders in each band | PASS |
| Q5 recomputes on-time deliveries from the minutes and band totals | PASS |
| Q9 uses the ratio of monetary sums on the original delivery's time band | PASS |
| Q6 reconciles to the full Phase 4 store-night calendar and day order contribution | PASS |
| Q7 independently ranks Phase 4 store-night totals by unrounded contribution per delivery | PASS |
| Q8 repeat customers are bounded by and reconcile to distinct night customers | PASS |
| Q12 uses a complete population with every raw assigned customer represented exactly once | PASS |
| Q12 denominators include zero-order users and group orders reconcile to all post-launch night orders | PASS |
| Q12 relative lift independently reconciles from exact cohort counts | PASS |

The companion CSV preserves unrounded numeric values, with one row per metric and result row.
