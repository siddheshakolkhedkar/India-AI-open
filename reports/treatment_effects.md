# Zippto Night Owl treatment effects

## Executive summary

Assignment to free delivery changed night orders by **0.096577 per assigned user** (+14.855%). Night variable contribution changed by **INR -12.48 per assigned user** (-30.962%). Holm-adjusted p-values were 1.661e-10 and 1.101e-47, respectively.

Across night and daytime deliveries, variable contribution changed by INR -7.47 per assigned user (95% CI [-13.77, -1.16]).

## Estimands and methods

Intention-to-treat compares `free_delivery` (21,098 customers) with `control` (20,902 customers). The customer is the independent randomization unit. Every assigned customer contributes, including those with zero night orders. All contrasts are treatment minus control. Tests are two sided at α = 0.05. This analysis plan was chosen after initial descriptive results were observed.

Welch's t-test and t interval are used for customer-level means. Binary outcomes use a two-proportion z-test and Newcombe intervals, with levels in percent and differences in percentage points. Ratio outcomes pool the customer numerators and denominators within each arm. Their p-values use the customer-level influence-function normal approximation, and their intervals use the bootstrap. The two primary p-values use Holm; the 14 exploratory secondary p-values use Benjamini–Hochberg. Confidence intervals are pointwise.

The percentile bootstrap uses 5,000 replicates, seed 62026, and batches of 64. Each arm is resampled independently at its original customer count. A customer's outcome fields remain paired. Each replicate recalculates ratios from its own sums. Undefined ratios from zero denominators are excluded. Relative lift is omitted when the control mean is nonpositive or a margin crosses zero. Valid replicate counts are in the CSV.

## Primary outcomes

| Outcome | Unit | Treatment n | Treatment mean (SD) | Control n | Control mean (SD) | Effect | SE | Welch 95% CI | Bootstrap 95% CI | Lift | Lift bootstrap 95% CI (%) | Raw p | Holm p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Night orders per assigned user | orders/user | 21,098 | 0.746706 (1.635) | 20,902 | 0.650129 (1.458) | 0.096577 | 0.015110 | [0.066960, 0.126193] | [0.065886, 0.126007] | +14.855% | [9.957, 19.782] | 1.661e-10 | 1.661e-10 |
| Night variable CM per assigned user | INR/user | 21,098 | 27.821053 (74.986) | 20,902 | 40.298440 (98.743) | -12.477387 | 0.856143 | [-14.155448, -10.799325] | [-14.173218, -10.804422] | -30.962% | [-34.318, -27.452] | 5.503e-48 | 1.101e-47 |

## Exploratory secondary outcomes

| Outcome | Effect unit | Treatment | Control | Effect | 95% CI | Lift | Raw p | BH p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Night conversion | pp | 21.528 | 21.175 | 0.353 | [-0.431, 1.137] | +1.668% | 0.3773 | 0.4063 |
| Night repeat incidence among all assigned users | pp | 18.969 | 17.630 | 1.339 | [0.599, 2.078] | +7.594% | 0.0003889 | 0.0006805 |
| Night orders per converting customer | orders/converter | 3.469 | 3.070 | 0.398 | [0.329, 0.466] | +12.971% | 1.359e-29 | 3.804e-29 |
| Night average order value | INR/order | 475.536 | 474.543 | 0.993 | [-4.463, 6.187] | +0.209% | 0.7081 | 0.7081 |
| Night GMV per assigned user | INR/user | 355.085 | 308.514 | 46.571 | [32.031, 61.112] | +15.095% | 3.473e-10 | 8.104e-10 |
| Night net revenue per assigned user | INR/user | 76.357 | 82.557 | -6.200 | [-9.669, -2.730] | -7.510% | 0.0004613 | 0.0007176 |
| Night delivery fee revenue per assigned user | INR/user | 0.000 | 16.253 | -16.253 | [-16.747, -15.759] | -100.000% | <1e-300 | <1e-300 |
| Night variable CM per order | INR/order | 37.258 | 61.985 | -24.727 | [-25.928, -23.609] | -39.892% | <1e-300 | <1e-300 |
| Night allocated final CM per order | INR/order | -32.914 | -8.315 | -24.599 | [-26.177, -23.006] | — | 6.342e-207 | 2.959e-206 |
| Night allocated final CM per assigned user | INR/user | -24.577 | -5.406 | -19.171 | [-20.500, -17.842] | — | 4.881e-174 | 1.708e-173 |
| Post-launch daytime orders per assigned user | orders/user | 3.454 | 3.421 | 0.033 | [-0.026, 0.091] | +0.954% | 0.2752 | 0.321 |
| Post-launch daytime variable CM per assigned user | INR/user | 336.550 | 331.537 | 5.012 | [-1.069, 11.093] | +1.512% | 0.1062 | 0.1352 |
| Post-launch total orders per assigned user | orders/user | 4.201 | 4.071 | 0.129 | [0.064, 0.195] | +3.173% | 0.0001155 | 0.000231 |
| Post-launch total variable CM per assigned user | INR/user | 364.371 | 371.836 | -7.465 | [-13.772, -1.158] | -2.008% | 0.02035 | 0.02849 |

## Conversion and frequency

Night orders per assigned user equal the conversion rate multiplied by orders per converter. A symmetric decomposition attributes 0.011544 orders per user to the conversion gap and 0.085032 to the frequency gap. These add to 0.096577.

Conversion is measured over everyone assigned. Converter frequency conditions on a post-treatment event, so the groups may contain different kinds of customers. AOV is total night GMV divided by total night orders. Assignment may change which baskets are observed. The comparison describes the arms' order mixes. Individual basket-size changes would require a different estimand.

## Financial impact decomposition

Night variable contribution equals merchandise margin plus delivery fees less rider and packaging costs. Total variable contribution adds daytime variable contribution. Cost rows are expense changes, so increases are subtracted in the reconciliation.

| Component | Treatment INR/user | Control INR/user | Effect INR/user | 95% CI INR/user | Observed treatment INR (95% CI) | Hypothetical rollout INR (95% CI) |
| --- | --- | --- | --- | --- | --- | --- |
| Night merchandise margin | 76.36 | 66.30 | 10.05 | [6.92, 13.18] | 212,105.08 [146,054.63, 278,155.54] | 422,239.71 [290,752.41, 553,727.02] |
| Night delivery fee revenue | 0.00 | 16.25 | -16.25 | [-16.75, -15.76] | -342,910.63 [-353,335.68, -332,485.58] | -682,635.63 [-703,388.88, -661,882.39] |
| Night rider cost | 43.31 | 37.71 | 5.60 | [3.88, 7.32] | 118,179.33 [81,937.90, 154,420.76] | 235,260.78 [163,114.60, 307,406.96] |
| Night packaging cost | 5.23 | 4.55 | 0.68 | [0.47, 0.88] | 14,263.02 [9,889.06, 18,636.99] | 28,393.54 [19,686.24, 37,100.84] |
| Night variable CM per assigned user | 27.82 | 40.30 | -12.48 | [-14.16, -10.80] | -263,247.90 [-298,651.65, -227,844.16] | -524,050.24 [-594,528.82, -453,571.66] |
| Post-launch daytime variable CM per assigned user | 336.55 | 331.54 | 5.01 | [-1.07, 11.09] | 105,750.70 [-22,548.12, 234,049.53] | 210,518.99 [-44,886.78, 465,924.75] |
| Post-launch total variable CM per assigned user | 364.37 | 371.84 | -7.47 | [-13.77, -1.16] | -157,497.20 [-290,563.88, -24,430.52] | -313,531.25 [-578,428.43, -48,634.08] |

The observed treatment-population estimate scales the difference and interval by the treatment count. The rollout scales both by the full assignment count versus universal control. This extrapolation assumes stable effects, no capacity changes, no interference, and unchanged fixed operating costs. Official allocated contribution assigns shared occupied-night fixed costs to deliveries; incremental variable contribution leaves the fixed schedule unchanged. Idle store-night charges remain outside arm allocations.

## Covariate-adjusted sensitivity

Regression uses HC3 standard errors and treatment interacted with centered pre-launch order count, GMV, prior activity, tenure, and city indicators. The treatment coefficient averages the fitted contrast at the pooled baseline means. The conversion model is a linear probability model, interpreted in percentage points. No post-treatment covariates enter the model. The table compares nominal p-values.

| Outcome | Unit | Unadjusted effect (95% CI) | Unadjusted p | Adjusted effect (95% CI) | Adjusted p | Same direction and nominal decision |
| --- | --- | --- | --- | --- | --- | --- |
| Night orders per assigned user | orders/user | 0.097 [0.067, 0.126] | 1.661e-10 | 0.097 [0.067, 0.127] | 1.498e-10 | Yes |
| Night variable CM per assigned user | INR/user | -12.477 [-14.155, -10.799] | 5.503e-48 | -12.492 [-14.172, -10.813] | 3.774e-48 | Yes |
| Night conversion | pp | 0.353 [-0.431, 1.137] | 0.3773 | 0.351 [-0.434, 1.135] | 0.3807 | Yes |
| Post-launch total variable CM per assigned user | INR/user | -7.465 [-13.772, -1.158] | 0.02035 | -7.129 [-12.304, -1.953] | 0.006939 | Yes |

Adjustment preserved the direction and nominal significance decision in 4 of 4 models. The sensitivity CSV includes the exact change in each estimate.

## Practical interpretation and limitations

The night order change corresponds to 9.66 orders per 100 assigned customers. The corresponding night variable contribution change is INR -1,247.74 per 100 assigned customers. Statistical significance describes sampling uncertainty. Fee revenue, incremental volumes and capacity determine whether the change is commercially worthwhile.

The experiment measures assignment to free delivery within the existing midnight operation. The launch decision, longer-run behavior, capacity effects and customer exposure without an order are outside the observed comparisons. Multiple exploratory outcomes and the post-descriptive analysis plan limit confirmatory claims.

## Validation

| Check | Result |
| --- | --- |
| All assignments appear exactly once, including zero-order users | PASS |
| Night order numerator, population, exact rate and lift reconcile to official Q12 | PASS |
| free_delivery conversion and repeat reconcile to the underlying delivery counts | PASS |
| free_delivery ratio estimates match direct SQL sums | PASS |
| free_delivery financial totals reconcile to independent Phase 4 order aggregation | PASS |
| control conversion and repeat reconcile to the underlying delivery counts | PASS |
| control ratio estimates match direct SQL sums | PASS |
| control financial totals reconcile to independent Phase 4 order aggregation | PASS |
| Incremental financial components reconcile at customer, arm and rollout scales | PASS |
| Converter frequency and conversion multiply to the assigned-user order rates | PASS |
| All reported confidence intervals have finite ordered bounds | PASS |
| All reported p-values are within zero and one | PASS |
| Holm p-values match independent adjustment | PASS |
| Benjamini-Hochberg p-values match independent adjustment | PASS |
| All sensitivity fits include every assigned customer and use only allowlisted baseline covariates | PASS |

Aggregate CSV outputs retain unrounded values. A dash denotes an undefined or inapplicable value. A CSV p-value of zero reflects floating-point underflow and is displayed as <1e-300 here.
