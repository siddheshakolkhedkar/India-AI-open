# Zippto Night Owl novelty and retention

## Findings

Across eight weeks the night-order lift was **14.855%**. Weeks 1–2 accounted for **52.27%** of the net incremental orders per assigned customer. The Holm-adjusted early-to-late contrast supports a decline in the order effect. The late order interval includes zero, so the remaining incremental demand is uncertain.

The night variable contribution effect was INR -0.972 per assigned user-week early and INR -2.001 late. 8 of 8 weekly point estimates were negative.

The panel includes all assigned customers every week. Contrasts are free delivery minus control. Night is 00:00 to 04:00 IST. Conversion effects are in percentage points. Intervals are pointwise 95% intervals. Weekly analyses are exploratory; p-values use Benjamini–Hochberg within each outcome's eight comparisons.

## Weekly treatment effects

| Week | Starts | Night orders T / C | Order effect [95% CI] | Order lift | Order BH p | Conversion pp [95% CI] | Conversion BH p | Variable CM INR/user [95% CI] | CM BH p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 2026-09-28 | 2,287 / 1,659 | +0.02903 [0.02224, 0.03582] | +36.57% | 4.486e-16 | +1.962 [1.456, 2.469] | 2.57e-13 | -0.768 [-1.204, -0.332] | 0.0005582 |
| 2 | 2026-10-05 | 2,117 / 1,649 | +0.02145 [0.01491, 0.02799] | +27.19% | 5.228e-10 | +1.397 [0.895, 1.899] | 1.98e-07 | -1.177 [-1.614, -0.740] | 1.514e-07 |
| 3 | 2026-10-12 | 2,012 / 1,779 | +0.01025 [0.00365, 0.01685] | +12.05% | 0.003734 | +0.584 [0.083, 1.084] | 0.03549 | -1.756 [-2.186, -1.325] | 3.602e-15 |
| 4 | 2026-10-19 | 1,908 / 1,652 | +0.01140 [0.00511, 0.01769] | +14.42% | 0.00101 | +0.738 [0.247, 1.230] | 0.008676 | -1.499 [-1.916, -1.082] | 2.576e-12 |
| 5 | 2026-10-26 | 1,863 / 1,675 | +0.00817 [0.00185, 0.01448] | +10.19% | 0.01498 | +0.529 [0.040, 1.019] | 0.04542 | -1.650 [-2.076, -1.224] | 6.408e-14 |
| 6 | 2026-11-02 | 1,934 / 1,703 | +0.01019 [0.00381, 0.01657] | +12.51% | 0.00349 | +0.652 [0.157, 1.147] | 0.01972 | -1.627 [-2.058, -1.196] | 2.223e-13 |
| 7 | 2026-11-09 | 1,856 / 1,711 | +0.00611 [-0.00031, 0.01253] | +7.47% | 0.0708 | +0.421 [-0.067, 0.908] | 0.1038 | -1.831 [-2.255, -1.408] | 9.314e-17 |
| 8 | 2026-11-16 | 1,777 / 1,761 | -0.00002 [-0.00632, 0.00627] | -0.03% | 0.994 | -0.242 [-0.732, 0.248] | 0.3326 | -2.170 [-2.595, -1.745] | 1.238e-22 |

The weekly CSV includes assigned and active customers, conversion rates, night GMV and ratio-of-sums AOV, variable and allocated night contribution, and daytime orders and variable contribution for both arms.

## Early versus late

Each customer's two weekly observations are averaged within each period. The late-minus-early change is then compared across assigned arms with a Welch test. This keeps each customer's observations together. Holm adjusts the three change tests. Period effects and their intervals describe the two windows separately.

| Outcome | Unit | Early T / C | Early effect [95% CI] | Late T / C | Late effect [95% CI] | Change in effect [95% CI] | Raw p | Holm p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Night orders | orders/user/week | 0.1044 / 0.0791 | +0.0252 [0.0200, 0.0305] | 0.0861 / 0.0831 | +0.0030 [-0.0019, 0.0080] | -0.0222 [-0.0279, -0.0165] | 2.348e-14 | 7.044e-14 |
| Night conversion | pp | 8.3586 / 6.6788 | +1.6798 [1.2751, 2.0845] | 7.0575 / 6.9682 | +0.0893 [-0.2986, 0.4773] | -1.5905 [-2.0138, -1.1673] | 1.801e-13 | 3.602e-13 |
| Night variable CM | INR/user/week | 3.9029 / 4.8751 | -0.9722 [-1.3018, -0.6426] | 3.1782 / 5.1788 | -2.0006 [-2.3191, -1.6821] | -1.0284 [-1.4308, -0.6260] | 5.503e-07 | 5.503e-07 |

## Treatment-by-week regressions

OLS uses treatment, categorical week effects, and treatment-by-week interactions with 42,000 customer clusters. Week 1 is the reference. The supplementary linear interaction retains the categorical week main effects. Each set of three p-values uses Holm.

| Outcome | Joint F | df | Joint p / Holm p | Linear trend [95% CI] per week | Trend p / Holm p |
| --- | --- | --- | --- | --- | --- |
| Night orders | 9.609 | 7, 41,999 | 5.395e-12 / 1.619e-11 | -0.0034 [-0.0043, -0.0025] | 5.477e-14 / 1.643e-13 |
| Night conversion | 9.345 | 7, 41,999 | 1.269e-11 / 2.537e-11 | -0.2419 [-0.3071, -0.1766] | 3.797e-13 / 7.593e-13 |
| Night variable CM | 4.291 | 7, 41,999 | 9.379e-05 / 9.379e-05 | -0.1530 [-0.2152, -0.0908] | 1.432e-06 / 1.432e-06 |

The night orders treatment effect decreased on the fitted linear trend. The night conversion treatment effect decreased on the fitted linear trend. The night variable cm treatment effect decreased on the fitted linear trend.

## Retention cohorts

Cohorts start in each customer's first observed night-order week. A cell is the share of that cohort with at least one order in the indicated later week. The eligible denominator for every observed cell is the cohort size; dashes mark horizons outside observation. Cohort comparisons are descriptive because customers enter them after assignment.

### overall

| First week | Cohort size | +0 | +1 | +2 | +3 | +4 | +5 | +6 | +7 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 3,191 | 100.00% | 34.03% | 33.19% | 31.84% | 31.56% | 32.28% | 31.53% | 31.81% |
| 2 | 2,042 | 100.00% | 31.68% | 32.76% | 31.44% | 33.20% | 30.36% | 32.66% | — |
| 3 | 1,393 | 100.00% | 31.16% | 30.22% | 32.74% | 29.43% | 31.95% | — | — |
| 4 | 870 | 100.00% | 33.22% | 31.49% | 32.18% | 30.34% | — | — | — |
| 5 | 602 | 100.00% | 31.06% | 32.23% | 31.23% | — | — | — | — |
| 6 | 406 | 100.00% | 32.76% | 27.34% | — | — | — | — | — |
| 7 | 289 | 100.00% | 32.53% | — | — | — | — | — | — |
| 8 | 175 | 100.00% | — | — | — | — | — | — | — |

### free_delivery

| First week | Cohort size | +0 | +1 | +2 | +3 | +4 | +5 | +6 | +7 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 1,809 | 100.00% | 36.21% | 33.83% | 33.61% | 32.39% | 33.94% | 32.01% | 30.51% |
| 2 | 1,063 | 100.00% | 32.74% | 33.58% | 33.49% | 34.81% | 30.76% | 32.36% | — |
| 3 | 658 | 100.00% | 33.13% | 33.13% | 32.67% | 30.70% | 29.79% | — | — |
| 4 | 396 | 100.00% | 36.11% | 33.84% | 35.61% | 30.56% | — | — | — |
| 5 | 240 | 100.00% | 35.42% | 32.08% | 35.42% | — | — | — | — |
| 6 | 173 | 100.00% | 35.84% | 28.32% | — | — | — | — | — |
| 7 | 129 | 100.00% | 31.01% | — | — | — | — | — | — |
| 8 | 74 | 100.00% | — | — | — | — | — | — | — |

### control

| First week | Cohort size | +0 | +1 | +2 | +3 | +4 | +5 | +6 | +7 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 1,382 | 100.00% | 31.19% | 32.34% | 29.52% | 30.46% | 30.10% | 30.90% | 33.50% |
| 2 | 979 | 100.00% | 30.54% | 31.87% | 29.21% | 31.46% | 29.93% | 32.99% | — |
| 3 | 735 | 100.00% | 29.39% | 27.62% | 32.79% | 28.30% | 33.88% | — | — |
| 4 | 474 | 100.00% | 30.80% | 29.54% | 29.32% | 30.17% | — | — | — |
| 5 | 362 | 100.00% | 28.18% | 32.32% | 28.45% | — | — | — | — |
| 6 | 233 | 100.00% | 30.47% | 26.61% | — | — | — | — | — |
| 7 | 160 | 100.00% | 33.75% | — | — | — | — | — | — |
| 8 | 101 | 100.00% | — | — | — | — | — | — | — |

## Sustained engagement

| Active night weeks | Overall | Free delivery | Control |
| --- | --- | --- | --- |
| 0 | 33,032 | 16,556 | 16,476 |
| 1 | 1,582 | 690 | 892 |
| 2 | 2,643 | 1,269 | 1,374 |
| 3 | 2,465 | 1,265 | 1,200 |
| 4 | 1,541 | 888 | 653 |
| 5–8 | 737 | 430 | 307 |

| Metric | Overall | Free delivery | Control |
| --- | --- | --- | --- |
| Exactly one active night week | 1,582 | 690 | 892 |
| At least two active night weeks | 7,386 | 3,852 | 3,534 |
| At least four active night weeks | 2,278 | 1,318 | 960 |
| Active in both early and late periods | 2,808 | 1,526 | 1,282 |
| Multiple orders in only one active week | 301 | 150 | 151 |
| Two or more orders, any weeks | 7,687 | 4,002 | 3,685 |

Of 8,968 night customers, 7,687 placed multiple orders. Of those repeat customers, 7,386 returned in at least two distinct weeks and 301 (3.92%) confined all their night orders to one week.

The following intention-to-treat comparisons use everyone assigned. Binary effects have Newcombe intervals and two-proportion tests, with Holm adjustment across these three comparisons.

| Metric | Treatment % | Control % | Effect pp [95% CI] | Raw p | Holm p |
| --- | --- | --- | --- | --- | --- |
| At least two active night weeks | 18.258 | 16.907 | +1.350 [0.622, 2.078] | 0.0002789 | 0.0002789 |
| At least four active night weeks | 6.247 | 4.593 | +1.654 [1.222, 2.088] | 7.214e-14 | 2.164e-13 |
| Active in both early and late periods | 7.233 | 6.133 | +1.100 [0.622, 1.577] | 6.46e-06 | 1.292e-05 |

## Interpretation and follow-up

Changes in the treatment effect are tested directly through the early-to-late contrast and the clustered regressions. The weekly levels and the selected first-order cohorts provide descriptive context.

The fee offer remained active during all eight weeks. Longer-run habit formation and retention after withdrawal remain unobserved. A follow-up could randomize continued versus withdrawn fee waivers among previously eligible users, predefine follow-up windows, and measure both engagement and contribution after the offer ends.

## Validation

| Check | Result |
| --- | --- |
| All 17 Phase 6.1 dataset checks still pass | PASS |
| Eight unique weeks contain the complete assignment population with unique customer-week keys | PASS |
| Early and late periods use two disjoint weeks each | PASS |
| Active weeks are in range and match the experiment users table | PASS |
| Weekly orders, GMV and contribution reconcile exactly to Phase 4, excluding idle cost from allocated CM | PASS |
| Weekly arm totals reconcile to the Phase 6.2 per-assigned-user outcomes | PASS |
| Cohort sizes reconcile to unique night customers overall and in each arm | PASS |
| Week 0 retention is 100% for each nonempty cohort | PASS |
| Unobservable retention is NULL and all observed rates and denominators are valid | PASS |
| Regression inference clusters all eight records per assigned customer | PASS |
| Every adjusted p-value is valid and each reported interval has ordered bounds | PASS |
| The late-minus-early contrast equals the change in treatment effects | PASS |
