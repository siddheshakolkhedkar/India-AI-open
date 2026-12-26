# Zippto Night Owl cleaning reconciliation

The pipeline published **316,981 valid deliveries** to `clean.orders` and passed all **39 validation checks**.

## Raw tables

| Table | Raw rows |
| --- | ---: |
| `raw.orders` | 340,249 |
| `raw.customers` | 42,000 |
| `raw.stores` | 28 |
| `raw.riders` | 240 |
| `raw.experiment_assignment` | 42,000 |
| `raw.rider_costs` | 24 |
| `raw.cost_sheet` | 1 |

## Transaction reconciliation

| Step | Before | After | Rows excluded or excess | Refund events incorporated |
| --- | ---: | ---: | ---: | ---: |
| Type conversion | 340,249 | 340,249 | 0 | 0 |
| City standardization | 340,249 | 340,249 | 0 | 0 |
| IST timestamp standardization | 340,249 | 340,249 | 0 | 0 |
| Deduplicate by order ID and status | 340,249 | 336,547 | 3,702 | 0 |
| Exclude flagged test transactions | 336,547 | 335,647 | 900 | 0 |
| Exclude other refunds of test deliveries | 335,647 | 335,647 | 0 | 0 |
| Separate cancellations | 335,647 | 326,986 | 8,661 | 0 |
| Incorporate refund events | 326,986 | 316,981 | 0 | 10,005 |
| Dimension joins and feature derivation | 316,981 | 316,981 | 0 | 0 |

City mapping standardized 102,359 raw rows. The pipeline converted 102,224 UTC timestamps to local IST.
The non-test column below excludes flagged transactions. Refunds linked to test deliveries are then excluded separately.

| Status | Raw | Deduplicated | After flagged test exclusion |
| --- | ---: | ---: | ---: |
| CANCELLED | 8,793 | 8,691 | 8,661 |
| DELIVERED | 321,328 | 317,851 | 316,981 |
| REFUNDED | 10,128 | 10,005 | 10,005 |

## Refund linkage and delivery totals

- 10,128 raw refund events total INR 3,414,789.14 in absolute GMV. Direct order-ID matching links 0 of those events to a delivery.
- 10,005 deduplicated refund events total INR 3,374,553.45. Test exclusions cover 0 flagged refund events and 0 additional events linked to test deliveries, together worth INR 0.00.
- Terminal `-R` linkage validated 10,005 refund events against 10,005 original deliveries. The refund event table retains the refund IDs and timestamps.
- Delivered GMV is INR 179,631,206.20. Incorporated refunds total INR 3,374,553.45, yielding INR 176,256,652.75 net GMV.
- Night deliveries total 29,343 and day deliveries total 287,638. There are 143,255 pre-launch and 173,726 post-launch deliveries.

## Validation outcomes

| Check | Violations | Result |
| --- | ---: | --- |
| Ambiguous non-test refund links | 0 | PASS |
| City mismatches with customers, stores or riders | 0 | PASS |
| Conflicting normalized transaction identities | 0 | PASS |
| Cumulative refunds exceeding original GMV | 0 | PASS |
| Delivered count changes after dimension and refund joins | 0 | PASS |
| Deliveries before customer signup | 0 | PASS |
| Deliveries outside the Night and Day partition | 0 | PASS |
| Inconsistent date, week, time, launch or on-time features | 0 | PASS |
| Incorrect per-delivery refund or net GMV values | 0 | PASS |
| Invalid assignment keys, dates or groups | 0 | PASS |
| Invalid customer keys or signup dates | 0 | PASS |
| Invalid discounts after test removal | 0 | PASS |
| Invalid rider keys | 0 | PASS |
| Invalid store keys or night flags | 0 | PASS |
| Invalid, missing or duplicate hourly rider costs | 0 | PASS |
| Launch, night and IST conversion boundary fixture failures | 0 | PASS |
| Missing or duplicate delivered order IDs | 0 | PASS |
| Missing or inconsistent dimensions and assignments | 0 | PASS |
| Missing or invalid minutes | 0 | PASS |
| Missing or invalid monetary values | 0 | PASS |
| Missing or invalid order status, test flag, source or identity | 0 | PASS |
| Missing or invalid order timestamp | 0 | PASS |
| Missing or unexpected canonical cities | 0 | PASS |
| Negative or missing net GMV, nonpositive delivered GMV or negative fees | 0 | PASS |
| Night deliveries at stores without night service | 0 | PASS |
| Non-delivered records in clean.orders | 0 | PASS |
| Non-test refund IDs without the terminal suffix | 0 | PASS |
| Non-test refund identity mismatches | 0 | PASS |
| Nonnegative non-test refund GMV | 0 | PASS |
| Pre-launch night deliveries | 0 | PASS |
| Refund amount does not reconcile between refunds and orders | 0 | PASS |
| Refund count changes after test exclusion and linkage | 0 | PASS |
| Refund groups lost or multiplied in the delivery join | 0 | PASS |
| Rows lost or added during type, city and timestamp normalization | 0 | PASS |
| Test records in clean.orders | 0 | PASS |
| Test refund records or refunds of test deliveries in clean.refunds | 0 | PASS |
| Total GMV less refunds does not equal total net GMV | 0 | PASS |
| Unmapped city values | 0 | PASS |
| Unmatched non-test refunds | 0 | PASS |

## Cleaning decisions

- The normalized transaction table retains each source row and its original ID, city, timestamp and typed-field inputs. Monetary values use two decimal places. Delivery minutes retain fractional values, and blanks in optional fields become NULL.
- Recognized city aliases are mapped across orders and dimensions. UTC timestamps ending in Z are converted explicitly to Asia/Kolkata. Naive local timestamps are retained.
- Status is part of transaction identity. For equivalent repeats, the representative is chosen by lexical source order (app before legacy POS), followed by original values. A conflicting normalized payload fails the transaction.
- The suffix rule is supported by observed delivery matches and the customer, store, rider, city, sign and cumulative amount checks. Refund amounts are aggregated at the original delivery key and inherit its date, time band, city and experiment group through the left join.
- Weeks start on Monday and are anchored to August 3, 2026. Night runs from 00:00 up to 04:00 IST and launch starts September 28, 2026 at 00:00 IST.
- Dimensions are joined without dropping deliveries. The cost sheet stays in the raw schema for later use.
