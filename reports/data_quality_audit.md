# Zippto Night Owl data quality audit

## Executive summary

- Profiled all seven raw tables. The 340,249 order rows yield 336,547 diagnostic rows. Exact matching identifies 1,133 excess rows, city and time matching within source identifies 2,155, and matching across timestamp sources identifies 3,702. These are overlapping comparisons.

- Delivery ID linkage is unavailable for 10,128 of 10,128 raw refund rows and 10,005 of 10,005 diagnostic refund rows. Stripping a terminal `-R` yields 10,005 diagnostic matches with consistent identity. Absolute refund GMV is INR 3,414,789.14 raw and INR 3,374,553.45 after diagnostic deduplication.

- Under the candidate suffix linkage, cumulative refunds exceed the original GMV for 79 IDs in raw data and 0 after diagnostic deduplication.

- Orders include 102,224 UTC timestamps and 238,025 local IST timestamps. 102,359 order rows use a known city variant. Of 1,473 pre-launch night records and 1,267 night records at night-disabled stores, 1,473 and 1,267 respectively are refund records.

- Missing customer references affect 917 test and 0 non-test rows. Discounts exceed GMV on 171 test and 0 non-test rows.

- Among diagnostic post-launch night deliveries dated on or after assignment, 0 of 15,754 free-delivery rows have a positive fee, and 0 of 13,589 control rows have a zero fee.

## Illustrative examples

These invented identifiers and scenarios illustrate the rules. They are unrelated to source records.

| Example | Scenario | Diagnostic |
| --- | --- | --- |
| DEMO-DELIVERY and DEMO-DELIVERY-R | Delivery and associated refund | Treat linked statuses as distinct transactions. |
| DEMO-TIME | Two timestamp representations of the same event | Compare both in IST before identifying duplicates. |

The release omits record examples and granular diagnostic tables.

## Recommended cleaning sequence

1. Preserve raw IDs, source timestamps, and source provenance. Parse validation fields and quarantine unsupported values.
2. Map known city aliases and convert valid timestamps to IST before classifying night or launch.
3. Review source precedence and same-status repeats. Preserve distinct delivery and refund lifecycle events.
4. Validate dimension references, signup chronology, and store eligibility. Identify test and cancelled rows for exclusion from delivery measures.
5. Resolve refund linkage and verify assignment exposure and fee exceptions before calculating business metrics.

## Unresolved ambiguities

- The business definitions describe linkage by order ID. Confirm the inferred terminal `-R` convention before using it in cleaning or reporting.
- The dataset provides store eligibility and customer city snapshots. Historical changes, delivery geography, and guest checkout are undocumented.
- Assignment dates lack time-of-day and the dataset gives no detailed exemption, promo stacking, or treatment exposure rules.
- The source documentation gives no exhaustive promo-code vocabulary or precedence rule for cross-source records. The audit lists observed codes and retains both perspectives on duplication.
