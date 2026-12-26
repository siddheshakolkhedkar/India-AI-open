# Zippto Night Owl randomization checks

## Design and population

Customers are the randomization unit. Free delivery is the assigned treatment for post-launch night orders. The intended split is 50:50. The analysis starts from all assignments and left joins customer attributes, prior orders and subsequent order aggregates. Zero-order users and weeks remain eligible.

`analytics.experiment_users` contains **42,000 rows × 37 columns**. `analytics.experiment_user_weeks` contains **336,000 rows × 13 columns**, with eight weeks per assigned user.

## Assignment integrity

| Group | Assigned users | Assignment dates | Signup date range | No night orders | No post-launch orders | No orders in either period |
| --- | --- | --- | --- | --- | --- | --- |
| free_delivery | 21,098 | 2026-09-28 | 2025-06-30 to 2026-08-03 | 16,556 | 2,216 | 790 |
| control | 20,902 | 2026-09-28 | 2025-06-30 to 2026-08-03 | 16,476 | 2,204 | 876 |

The checks reconcile raw and cleaned assignments, verify one group and one launch-date assignment per customer, confirm full customer coverage, and check that signup precedes or coincides with assignment.

## Sample ratio mismatch

| Group | Observed | Expected | Allocation |
| --- | --- | --- | --- |
| free_delivery | 21,098 | 21,000 | 50.233% |
| control | 20,902 | 21,000 | 49.767% |

Pearson χ² = 0.914667, df = 1, p = 0.338879. No evidence of sample ratio mismatch at α = 0.05. The assignment mechanism itself remains unverified.

## Pre-treatment balance

The baseline uses deliveries strictly before 28 September 2026 at 00:00 IST. Pre-launch net GMV subtracts refunds processed before launch. This excludes 33 later refund events worth INR 13,216.16 on pre-launch deliveries. AOV and recency stay undefined for users with no prior orders.

Differences are treatment minus control. Numerical SMDs use the pooled sample standard deviation. Binary and city SMDs use the square root of the mean within-arm Bernoulli variance. Absolute SMD below 0.10 is a conventional diagnostic for practical balance. With several comparisons, individual unadjusted p-values are descriptive and should be read with the effect sizes.

| Metric | Treatment n | Treatment mean | Treatment SD | Control n | Control mean | Control SD | Mean difference | SMD | Welch p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Tenure at launch (days) | 21,098 | 253.617 | 115.247 | 20,902 | 256.569 | 115.801 | -2.952 | -0.0256 | 0.00884705 |
| Pre-launch orders per assigned user | 21,098 | 3.408 | 3.025 | 20,902 | 3.414 | 3.069 | -0.007 | -0.0021 | 0.825681 |
| Pre-launch GMV per assigned user (INR) | 21,098 | 1,961.779 | 1,815.376 | 20,902 | 1,972.911 | 1,849.818 | -11.131 | -0.0061 | 0.533723 |
| Pre-launch net GMV per assigned user (INR) | 21,098 | 1,925.671 | 1,786.075 | 20,902 | 1,938.620 | 1,822.565 | -12.949 | -0.0072 | 0.462169 |
| Pre-launch active weeks | 21,098 | 2.562 | 1.838 | 20,902 | 2.563 | 1.873 | -0.001 | -0.0008 | 0.936595 |

| Binary metric | Treatment active / assigned | Treatment % | Control active / assigned | Control % | Absolute difference (pp) | SMD | Two-proportion p |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Pre-launch active customer | 18,317 / 21,098 | 86.819% | 17,927 / 20,902 | 85.767% | 1.052 | 0.0306 | 0.00172561 |

## City balance

Pearson χ² = 2.406157, df = 3, p = 0.492489, Cramér’s V = 0.007569.

| City | Treatment n | Treatment % | Control n | Control % | Difference (pp) | SMD |
| --- | --- | --- | --- | --- | --- | --- |
| Bengaluru | 7,255 | 34.387% | 7,119 | 34.059% | 0.328 | 0.0069 |
| Gurugram | 3,729 | 17.675% | 3,798 | 18.171% | -0.496 | -0.0129 |
| Hyderabad | 3,727 | 17.665% | 3,731 | 17.850% | -0.185 | -0.0048 |
| Mumbai | 6,387 | 30.273% | 6,254 | 29.921% | 0.352 | 0.0077 |

## Observed post-launch night fee compliance

The compliance check uses zero fee for free delivery and a positive fee for control. The supplied materials do not specify an exhaustive control waiver policy. Exact observed fees are shown below. Affected customers are distinct within each row. Users without orders have no observed fee.

| Group | Fee (INR) | Deliveries | Customers | Compliant deliveries | Unexpected deliveries | Customers with unexpected fees |
| --- | --- | --- | --- | --- | --- | --- |
| free_delivery | All observed fees | 15,754 | 4,542 | 15,754 | 0 | 0 |
| free_delivery | 0.00 | 15,754 | 4,542 | 15,754 | 0 | 0 |
| control | All observed fees | 13,589 | 4,426 | 13,589 | 0 | 0 |
| control | 25.00 | 13,589 | 4,426 | 13,589 | 0 | 0 |

## Validation

| Check | Violations | Result |
| --- | --- | --- |
| All Phase 4 order IDs remain unique with one row per clean delivery | 0 | PASS |
| All assignment dates equal launch date | 0 | PASS |
| Both groups present and all assignments use a valid group | 0 | PASS |
| Complete customer coverage and signup no later than assignment | 0 | PASS |
| Customer-level post-launch counts reconcile to clean orders and preserve zero-order users | 0 | PASS |
| Day financials reconcile to Phase 4 | 0 | PASS |
| Every user has exactly eight distinct weeks with no extra users | 0 | PASS |
| Full baseline reconciles using only pre-launch orders and refunds, with undefined metrics NULL | 0 | PASS |
| Night financials reconcile to Phase 4, with idle fixed cost kept outside the arms | 0 | PASS |
| No customer assigned to both groups | 0 | PASS |
| Post-launch totals reconcile across night and day for every user | 0 | PASS |
| Raw and cleaned assignments match | 0 | PASS |
| Unique nonblank assignment keys | 0 | PASS |
| User rows are unique | 0 | PASS |
| Users match assignments and customer attributes, with valid treatment indicators | 0 | PASS |
| Weekly counts and financial metrics reconcile at customer level | 0 | PASS |
| Weekly dates, assignment groups and conversion flags align | 0 | PASS |
| Arm assignment and night order totals reconcile to official Q12 | 0 | PASS |

## Assessment and limitations

The observed allocation and baseline diagnostics support proceeding with intention-to-treat analysis of all assigned customers. The largest absolute baseline SMD was 0.0306.

The dataset contains assignment and completed-delivery records. It does not record whether customers without orders saw the offer. The user-level contribution measures preserve both variable margin and occupied-night allocations. Any idle store-night costs remain outside arm allocations. Baseline checks cover measured customer attributes and available pre-launch history.
