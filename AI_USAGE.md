# AI usage log

## 2026-12-25

1. Read the raw dataset README, business questions, cost sheet, and all six CSV headers. Confirmed that the existing virtual environment had DuckDB 2.0.1 and that the existing Git ignore rules covered the raw data and database.
2. Tested DuckDB's CSV settings for empty fields. The loader uses a NUL marker to preserve empty CSV fields as empty strings, including 280,899 empty promo codes.
3. Created the ingestion SQL and Python pipeline. The pipeline compares source record counts against the loaded counts before committing the transaction.
4. Ran the pipeline from the project root and again from `src` using the existing virtual environment. Both runs passed all seven count checks.
5. Forced a count mismatch in an in-memory database and verified that rollback restored the previous table and removed tables created during the failed transaction.
6. Reopened the persistent database and verified the three schemas, the seven raw tables, all CSV headers and VARCHAR types, and all loaded records against their sources. Confirmed Git ignores the raw data, database, and database WAL.

### Phase 2.2 audit

1. Reviewed the ingestion SQL and Python pipeline, raw README, business definitions, cost sheet, and CSV headers. Inspected raw city spellings, timestamp formats, status values, and assignment groups before defining diagnostic checks.
2. Built the SQL audit using session-local objects and a read-only DuckDB connection. Separated exact duplicates, same-source normalized repeats, and cross-source equivalents. The first checks found zero delivery IDs matching the raw refund IDs.
3. Inspected unmatched refund examples and tested a terminal `-R` suffix as a candidate linkage. The diagnostic results matched all 10,005 distinct refund IDs to deliveries with consistent identity. The candidate cumulative over-refund count was 79 IDs in raw data and zero after diagnostic deduplication.
4. Ran the audit with the existing virtual environment from the project root during development and from `src` for the final run. The final run generated 759 metric rows and 27 examples. SHA-256 of the DuckDB file was identical before and after the run.
5. Independently recomputed status and timestamp counts, duplicate counts, refund totals and linkage, and experiment fee histograms from the source CSVs. Checked result keys and percentages, per-column missingness coverage, Markdown sections, and the database catalog. The catalog contained the same seven raw tables, with no tables in `clean` or `analytics`.

### Phase 3 cleaning and validation

1. Reviewed the ingestion pipeline, diagnostic SQL and report, dataset documentation, and business definitions. The diagnostic audit disproved the initial assumption that refund IDs directly matched delivery IDs. The observed suffix suggested checking the corresponding delivery key, illustrated by `DEMO-DELIVERY-R` linking to `DEMO-DELIVERY` (invented identifiers). The audit checked candidate matches against delivery IDs and transaction identity. Phase 3 revalidates the suffix, unique linkage, identity fields, refund signs and cumulative amounts before publishing clean tables.
2. Implemented typed normalization and validated repeated order and status identities before deterministic deduplication. Added test exclusion, separate refund processing, dimension joins, derived delivery features, automated validation and Markdown reconciliation. Integrated cleaning into the pipeline transaction while retaining the standalone ingestion entry point.
3. Ran the complete pipeline twice with the existing virtual environment, from the project root and from `src`. Both runs passed all 39 checks. Clean table row fingerprints and schemas and the reconciliation file SHA-256 matched. All seven raw tables kept their original row fingerprints and column types.
4. Tested timezone independence, fractional minutes and exclusion of both flagged refunds and refunds of test deliveries in memory. Injected a conflicting duplicate, invalid timestamp, unmatched refund and excessive refund in separate transactions and verified rollback preserved the prior clean rows.
5. Verified standalone ingestion against all seven sources in memory. Reran the standalone audit against the on-disk database and confirmed that the database and both audit artifacts kept their SHA-256 hashes.

### Phase 4 unit economics

1. Reviewed the SQL pipeline, cleaning checks and reconciliation, business definitions, and both source cost files. Implemented the official original-GMV revenue formula using ingested costs. Kept refunds as separate measures.
2. Built the IST store-night calendar from the launch date and enabled stores, then spread occupied-night fixed costs across deliveries with exact fixed-point reconciliation. Added time-band, city, hourly, weekly and store rollups, break-even thresholds and hypothetical demand scenarios.
3. Ran the complete pipeline twice with the existing virtual environment, from the project root and from `src`. Both runs passed 39 cleaning and 28 economics checks. All 11 analytics tables and views matched across runs, as did the five report file hashes. The raw and clean table fingerprints and schemas matched their baselines.
4. Independently recomputed the waterfall, city margins, profitable store-night count, overall break-even threshold and all eight demand scenarios with Python Decimal. Checked the three CSV exports against their expected grains and financial reconciliations.
5. The observed calendar contained 896 occupied and zero idle store-nights. In an in-memory copy, removed a store-night's deliveries and verified that the full cost remained in the calendar and appeared in the hourless cost bucket. Also verified the nonpositive variable contribution case and rollback for missing or duplicate cost inputs.

### Phase 5 official business questions

1. Read the official wording and reviewed the ingestion, audit, cleaning and unit economics SQL. Added twelve independent read-only queries and generated the Markdown and CSV from their results. The generator reads official wording directly from the dataset and embeds the same SQL it executes.
2. Reconciled the delivery, duplicate and UTC counts to the cleaning and audit outputs. Independently verified counts from the raw CSV, delivery metrics from local timestamps and linked refunds, contribution from the full Phase 4 store-night calendar, and experiment lift from cohort counts.
3. Ran the final generator twice in the existing virtual environment, from the project root and from `src`. Both runs passed 20 checks and produced identical report hashes. Verified all 12 embedded SQL blocks and 75 CSV metrics against executed results. The database and earlier reports retained their original SHA-256 hashes.
4. Used an in-memory fixture to verify empty denominators, undefined lift when control has no night deliveries, retention of zero-order users, and city ranking before presentation rounding.

### Phase 6.1 experiment preparation and randomization

1. Reviewed the dataset documentation, SQL pipeline, cleaning reconciliation, unit economics and official Q12 result. Built customer and customer-week tables from the complete assignment population. Confirmed the source contains 33 refund events on pre-launch deliveries that were processed after launch and excluded them from baseline net GMV.
2. Added assignment and reconciliation checks to the full pipeline. Implemented a separately runnable read-only report using Pandas, SciPy and Statsmodels for allocation and pre-treatment balance diagnostics. Kept fee compliance separate and retained Phase 4's shared fixed cost allocations without charging store costs separately by arm.
3. Ran the full pipeline and report generator twice with the existing virtual environment from the root and from `src`. Both runs passed 39 cleaning, 28 economics and 18 experiment checks including Q12 reconciliation. Verified matching table/view fingerprints, schemas and report hashes. Earlier reports and non-experiment data matched their baselines.
4. Verified the final reporting runs left the database hash unchanged. Independently recomputed the allocation test, pooled standardized differences, prior activity proportions and city effect size. Confirmed 211,383 zero-order customer-weeks and 1,666 users with no orders. Customer-level data stayed inside the ignored DuckDB file.

### Phase 6.2 treatment effects

1. Reviewed the prepared experiment dataset, randomization diagnostics, official answers and Phase 4 cost model. Implemented the analysis after descriptive results had been observed, retaining all assigned customers under intention-to-treat.
2. Estimated two primary and 14 exploratory secondary outcomes, using Welch, Newcombe and customer influence-function methods as appropriate. Added a seeded 5,000-replicate customer bootstrap, Holm and Benjamini–Hochberg adjustments, HC3 regression sensitivity and a financial decomposition with scaled intervals.
3. Ran the final analysis twice with the existing virtual environment from the root and from `src`. Both runs passed 15 checks and produced byte-identical outputs. DuckDB and previous report hashes were unchanged.
4. Independently checked selected results against direct Phase 4 and cleaned assignment SQL, verified the exact-count Q12 lift, reproduced adjusted coefficients with separate-arm least squares, and checked paired bootstrap reproducibility and undefined relative-lift cases with synthetic data.

### Phase 6.3 novelty and retention

1. Reviewed the prepared customer-week panel, balance report, unit economics and Phase 6.2 results. Kept all assigned users in every week and compared weeks 1–2 with weeks 7–8 using each customer's change.
2. Added exploratory weekly contrasts, Holm-adjusted early-to-late tests, customer-clustered treatment-by-week regressions, descriptive first-night-order retention matrices and assigned-user sustained engagement contrasts.
3. Ran the final analysis twice with the existing virtual environment from the project root and from `src`. Both runs passed 12 checks, including rerunning the 17 Phase 6.1 dataset checks, and generated byte-identical report and CSV outputs. The database and previous report hashes were unchanged.
4. Independently verified every retention cell directly from cleaned deliveries and reproduced the clustered joint tests and trend statistics using balanced-panel contrasts. Verified weekly financial totals against Phase 4 and arm totals against Phase 6.2.

### Phase 7.1 dashboard data and KPI validation

1. Reviewed the analytical models and existing business, financial, experiment and retention reports. Built read-only exports for operation cells, grouped capped activity patterns, the complete store-night calendar, and validated economics and experiment results.
2. Added a loader that reads only the deployable files and KPI functions that aggregate selected numerators and denominators. Kept idle-night costs separate for partial arm and hour selections. Documented rare-pattern and small-cell disclosure risks before any publication.
3. Exported the fourteen files twice using the existing virtual environment. Both exports had identical hashes and the database and prior reports matched their initial hashes. Verified Git ignores raw files, DuckDB and its WAL, environment files, and Streamlit secrets.
4. Ran all 47 pytest checks successfully. Reconciled Q1–Q9 and Q12, tested exact filtered repeat counts against independent DuckDB customer frequencies, verified the store-night calendar and synthetic idle costs, and loaded the assets in an isolated Python process with DuckDB imports blocked.

### Public release candidate

1. Reviewed the competition documentation and prior disclosure audit. Found no statement confirming synthetic provenance or permitting redistribution. Kept private assets separate from the candidate.
2. Built city, week, IST band and experiment-arm operational aggregates. Precomputed exact customer counts from DuckDB and released contiguous unions of aligned four-week blocks after testing overlapping selections. Replaced store and hourly drill-downs with city and week detail. Pooled active weeks 5–8 because narrower bins could be reconstructed using weekly conversion totals.
3. Prepared a standalone package with reviewed code, SQL, aggregate assets and sanitized reports. Used invented identifiers in the report examples. Reconciled all 12 official answers, and independently checked every public customer-count lookup against DuckDB.
4. Ran 47 dashboard tests and verified all four public pages in a fresh environment without DuckDB. Exercised the filters, city drill-down, economics controls, reset, empty scopes and unavailable customer-count messaging. Confirmed the local Streamlit health endpoint responded.

## 2026-12-26

### Daytime behaviour and cannibalization bonus

1. Reviewed the official IST definitions, Phase 4 financial logic, complete experiment assignment model and published randomized effects.
2. Created temporary DuckDB rollups and an aggregate analysis for all 42,000 assigned customers. Calculated intervals from customer-level changes, checked pre-launch slopes, and ran a baseline-adjusted sensitivity analysis. Compared the observational results with the existing randomized estimates and added an exploratory randomized total-order contrast.
3. Matched all 16 weekly order and financial totals to Phase 4, verified customer-level counts and adoption against Phase 6, and reproduced four existing randomized estimates and intervals. Ran the bonus twice with byte-identical outputs and verified 43 existing files were unchanged, including the database. All 47 existing tests passed.

### Four-week night demand forecasting bonus

1. Reconciled 56 complete IST dates and 29,343 cleaned night deliveries to the Phase 4 store-night calendar. Compared four models on expanding-window 7- and 14-day forecasts and separately scored one 28-day holdout.
2. Selected the trailing seven-day moving average by mean short-horizon WAPE, refit it on all 56 days, and simulated 20,000 paths with a seeded weekly residual bootstrap. Calculated weekly bands from simulated totals and applied the observed Phase 4 contribution and fixed-cost parameters.
3. Independently reproduced the moving-average recursion and weekly totals and exercised all four model simulation paths. Two runs produced identical files and 45 existing inputs and outputs kept their hashes. All 47 existing tests passed.

## 2026-12-27

### Frontend refinement and Ask the Data bonus

1. Used Antigravity with the UI/UX Pro Max and UI Animation skills to refine the dashboard with a minimal landing page, text branding, top navigation, accessible filters and a consistent pastel background. The user reviewed the interface and rejected several background treatments. Automated rendering checks did not establish that the attempted moving shapes were visible; the final design retains the accepted background.
2. Implemented Ask Zippto as a floating chat widget. The backend retrieves figures from allowlisted aggregate exports and validated metric functions, then optionally uses the Gemini Interactions API for natural-language explanations. It preserves scope and customer-count restrictions, rejects unsupported queries, reads credentials from environment variables or Streamlit secrets, and returns deterministic answers on API failures.
3. Antigravity's first accuracy checks failed and the retrieval logic was revised. The final reported tests covered nine cases across orders, contribution, cities, A/B lift, retention, aligned filter ranges, forecast and unsupported input, plus simulated API failure. AppTest reported navigation and chat-history persistence across all six pages. The user confirmed that the chatbot worked during local testing and checked the deployed dashboard.
4. Reviewed the published chatbot implementation and documentation. The model receives retrieved aggregate figures and is instructed to cite them, but its generated wording is not independently verified for every response. Use the official answer table and validated reports to check the figures. The user reported some latency and chose to retain the working release for submission.
