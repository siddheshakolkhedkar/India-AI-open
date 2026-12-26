# Zippto Night Owl release candidate

This package is for local review pending confirmation of redistribution rights. The competition README, official questions and cost sheet establish neither synthetic provenance nor permission to redistribute derived data, reports or dashboard access.

## Run the standalone dashboard

```powershell
python -m pip install -r dashboard/requirements.txt
python -m streamlit run dashboard/public_app.py
```

Run these commands from this package directory. The app reads only the allowlisted aggregate files in `data/dashboard/`. The package includes reviewed app source, the release and official-answer SQL, and reviewed reports. Rebuilding the exports or executing the official SQL requires the private analyst database. The local analyst app and full-resolution pipeline run separately.

## Available detail

- City, any contiguous dataset-week range, day/night in IST, and experiment arm remain available. City-to-week drill-down and city-by-band economics replace individual-store and hourly drill-downs. Operational data uses exact city × week × band × arm cells. Shared idle costs retain the official cost treatment.
- DuckDB computes exact distinct and repeat delivery-customer counts. Customer KPIs use contiguous unions of weeks 1–4, 5–8, 9–12 and 13–16. Weeks 9–16 are the default post-launch scope. Other week ranges retain exact operational KPIs and explicitly mark customer counts and repeat rate unavailable. The all-hours count accounts for customers who used both bands.
- Official answers, experiment estimates, intervals, p-values and retention remain at their validated scopes. The fixed experiment engagement chart separates zero active weeks and pools 5–8 active weeks. Both the chart export and report use the same pooled count.
- The daytime comparison uses network-level adoption groups across all assigned users. The Demand Forecast page uses network-level daily totals and weekly projections. Both keep their validated analysis scopes when sidebar filters change. Only aggregate bonus exports are included.
- The generated analytical reports omit source-record examples and granular audit, store and hourly tables. The examples in the audit and AI usage log are explicitly invented. The submission business PDF includes a fixed post-launch city-by-hour profitability table. Positive city-hour cells have at least 249 deliveries across the eight weeks. The table has no store, week or experiment-arm cuts.

## Disclosure review and remaining risks

- The private assets contained 39,829 singleton customer patterns and 150 singleton operational cells. The dashboard assets carry no customer patterns, transaction rows, source entity identifiers, individual hours or store-level cuts.
- DuckDB can precompute exact counts for all 136 contiguous ranges without exporting customer records. Comparing four exact repeat counts with overlapping endpoints produced 38 differences of magnitude one across the tested city, arm and time-band groups. The same comparisons yielded no nonzero differences with magnitude below 10 after applying the four-week boundaries. The release also checks small direct counts, one-delivery complements and day/night intersections.
- Weekly experimental conversion totals reveal the total number of active customer-weeks. Pooling only weeks 7 and 8 would leave enough information to recover both original bins, so the experiment engagement chart pools weeks 5–8. Retention counts and their complements are also checked.
- These checks cover specific reconstruction routes. Exact money totals can still support inference with auxiliary information, especially for sparse refund contributors. Exact aggregate counts and published model statistics are not a formal privacy guarantee. Review the release together with any companion competition submissions or external datasets before sharing.
- Share only this package once the organizer confirms redistribution terms and accepts the residual disclosure risk. The analyst repository's Git history still contains source identifiers in audit materials and the AI usage log, plus identifiable store-level economics and rare engagement counts.

## Build verification

The minimum positive operational contributor count was 6. The minimum positive tested customer count or difference was 41. An independent DuckDB aggregation matched every released customer count. The exported dashboard assets and official answer CSV reconciled to all 12 queries.
