# Zippto Night Owl unit economics

## Executive financial summary

Post-launch night deliveries generated INR 1,429,286.57 in variable contribution and INR -631,513.43 after fixed store costs. Contribution per delivery was INR -21.52 at night and INR 97.17 during the day. Hyderabad had the lowest night contribution per order at INR -52.14.

## Financial formulas and assumptions

- The ingested cost sheet sets merchandise margin at 22.00%, packaging at INR 7.00 per delivery, and fixed night service at INR 2,300.00 per enabled store per date. Rider cost comes from the ingested schedule for the delivery's IST hour.
- Discounted GMV is original GMV less discount. Net revenue is merchandise margin on discounted GMV plus delivery fees. Refund amount and net GMV are retained separately from the official margin calculation.
- Variable contribution is net revenue less rider and packaging costs. Final contribution also subtracts night store costs. An occupied store-night shares its fixed cost across all its deliveries, including both experiment groups. Allocations balance exactly at 12 decimal places.
- Per-order figures divide aggregate totals by delivered orders. Contribution as a share of GMV uses original GMV.

## Post-launch night versus day waterfall

Financial values are in INR except counts and percentages.

| Metric | Night | Day |
| --- | --- | --- |
| Delivered orders | 29,343 | 144,383 |
| GMV | 13,940,154.26 | 83,063,651.18 |
| Refund amount, tracked separately | 378,998.28 | 1,503,782.75 |
| Net GMV | 13,561,155.98 | 81,559,868.43 |
| Discounts | 318,078.94 | 1,693,106.82 |
| Delivery fees | 339,725.00 | 2,165,745.00 |
| Merchandise margin | 2,996,856.57 | 17,901,519.76 |
| Net revenue | 3,336,581.57 | 20,067,264.76 |
| Rider cost | 1,701,894.00 | 5,026,270.00 |
| Packaging | 205,401.00 | 1,010,681.00 |
| Variable cost | 1,907,295.00 | 6,036,951.00 |
| Variable contribution | 1,429,286.57 | 14,030,313.76 |
| Allocated fixed store cost | 2,060,800.00 | 0.00 |
| Unallocated idle-store cost | 0.00 | 0.00 |
| Total fixed store cost | 2,060,800.00 | 0.00 |
| Final contribution margin | -631,513.43 | 14,030,313.76 |
| Average order value | 475.08 | 575.30 |
| Net revenue per order | 113.71 | 138.99 |
| Rider cost per order | 58.00 | 34.81 |
| Fixed cost per order | 70.23 | 0.00 |
| Variable contribution per order | 48.71 | 97.17 |
| Final contribution per order | -21.52 | 97.17 |
| Contribution as % of GMV | -4.53% | 16.89% |

## City profitability ranking

Cities are ordered by final night contribution per delivery. Amounts are in INR.

| City | Night orders | GMV | Variable CM | Fixed cost | Final CM | CM per order |
| --- | --- | --- | --- | --- | --- | --- |
| Bengaluru | 10,070 | 4,806,626.25 | 497,384.28 | 515,200.00 | -17,815.72 | -1.77 |
| Mumbai | 8,973 | 4,243,680.65 | 430,778.42 | 515,200.00 | -84,421.58 | -9.41 |
| Gurugram | 5,239 | 2,469,618.56 | 249,820.05 | 515,200.00 | -265,379.95 | -50.65 |
| Hyderabad | 5,061 | 2,420,228.80 | 251,303.83 | 515,200.00 | -263,896.17 | -52.14 |

## Fixed store cost reconciliation

The calendar covers 2026-09-28 through 2026-11-22, inclusive. 16 enabled stores × 56 dates = 896 store-nights.

| Cost component | Store-nights | INR |
| --- | --- | --- |
| Occupied nights, allocated to deliveries | 896 | 2,060,800.00 |
| Idle nights, retained separately | 0 | 0.00 |
| Complete calendar | 896 | 2,060,800.00 |

An idle night keeps its full fixed cost. Its contribution equals the negative fixed cost and its per-order metrics are undefined.

## Night break-even

Break-even volume divides fixed cost per store-night by average variable contribution per delivery. The minimum whole-order target rounds that threshold up. Required growth uses the continuous threshold and assumes average variable contribution stays constant as demand changes. A loss-making cohort with nonpositive variable contribution cannot break even through more volume. The fixed cost reduction column shows the current shortfall, which can exceed the available fixed cost.

| Scope | Store-nights | Orders per night | Variable CM per order | Break-even orders per night | Whole orders | Growth needed | CM surplus or shortfall | Fixed reduction needed | Profitable nights |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Overall | 896 | 32.75 | 48.71 | 47.22 | 48 | 44.18% | -631,513.43 | 631,513.43 | 141 (15.74%) |
| Bengaluru | 224 | 44.96 | 49.39 | 46.57 | 47 | 3.58% | -17,815.72 | 17,815.72 | 98 (43.75%) |
| Gurugram | 224 | 23.39 | 47.68 | 48.23 | 49 | 106.23% | -265,379.95 | 265,379.95 | 0 (0.00%) |
| Hyderabad | 224 | 22.59 | 49.65 | 46.32 | 47 | 105.01% | -263,896.17 | 263,896.17 | 1 (0.45%) |
| Mumbai | 224 | 40.06 | 48.01 | 47.91 | 48 | 19.60% | -84,421.58 | 84,421.58 | 42 (18.75%) |

Overall, observed night demand averaged 32.75 deliveries per store-night and 48.71 INR variable contribution per delivery.

## Hypothetical night demand sensitivity

These scenarios hold average variable contribution per order and total fixed costs constant. Projected volume is expressed in order-equivalents and can be fractional.

| Demand increase | Projected orders | Projected CM (INR) | Projected CM per order (INR) |
| --- | --- | --- | --- |
| +0% | 29,343.00 | -631,513.43 | -21.52 |
| +10% | 32,277.30 | -488,584.77 | -15.14 |
| +20% | 35,211.60 | -345,656.12 | -9.82 |
| +30% | 38,145.90 | -202,727.46 | -5.31 |
| +40% | 41,080.20 | -59,798.80 | -1.46 |
| +50% | 44,014.50 | 83,129.86 | 1.89 |
| +75% | 51,350.25 | 440,451.50 | 8.58 |
| +100% | 58,686.00 | 797,773.14 | 13.59 |

## Validation outcomes

All 39 cleaning checks passed before the 28 unit economics checks.

| Check | Violations | Result |
| --- | --- | --- |
| All occupied nights have a calendar row | 0 | PASS |
| All orders have the configured packaging expense | 0 | PASS |
| All orders have the correct hourly rider cost | 0 | PASS |
| Allocated and idle fixed costs sum exactly to calendar cost | 0 | PASS |
| Calendar fixed cost equals configured cost times expected store-nights | 0 | PASS |
| Calendar store, date, fixed cost and zero-order margins are valid | 0 | PASS |
| Cost sheet has exactly one valid configuration row | 0 | PASS |
| Each night order matches its enabled store-night and equal cost share | 0 | PASS |
| Every enabled store has each date from launch through the last delivery | 0 | PASS |
| Hourly and city-hour outputs retain all IST hours | 0 | PASS |
| Hourly rollups separate idle fixed costs into a blank-hour row | 0 | PASS |
| Night break-even and sensitivity use the observed fixed and variable totals | 0 | PASS |
| No day or pre-launch deliveries receive night fixed costs | 0 | PASS |
| Occupied store-night allocations reconcile exactly | 0 | PASS |
| Order economics IDs remain unique and nonnull | 0 | PASS |
| Order economics count matches clean.orders | 0 | PASS |
| Order economics preserves source rows and values | 0 | PASS |
| Order-level revenue, variable costs and contribution reconcile | 0 | PASS |
| Raw rider costs cover each IST hour exactly once with valid costs | 0 | PASS |
| Revenue and expenses reconcile across the city rollup | 0 | PASS |
| Revenue and expenses reconcile across the city_hour rollup | 0 | PASS |
| Revenue and expenses reconcile across the hour rollup | 0 | PASS |
| Revenue and expenses reconcile across the overall rollup | 0 | PASS |
| Revenue and expenses reconcile across the store rollup | 0 | PASS |
| Revenue and expenses reconcile across the week rollup | 0 | PASS |
| Store-night calendar count equals enabled stores times calendar days | 0 | PASS |
| Store-night revenue and costs reconcile without join duplication | 0 | PASS |
| Zero denominators produce NULL financial ratios | 0 | PASS |

## Limitations

- Costs follow the provided schedule and the store dimension snapshot. The source does not provide actual nightly operating expenses or changes in store eligibility.
- The sensitivity assumes an unchanged mix of stores, prices, promotions, riding costs and orders. Demand changes could alter variable margins or store capacity.
- The official margin formula excludes refunds. The reports retain refund amounts and net GMV for separate reconciliation.

Public edition omits store and individual-hour tables.
