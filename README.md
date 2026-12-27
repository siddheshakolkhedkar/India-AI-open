# Zippto Night Owl

**Should Zippto keep midnight delivery and waive its ₹25 fee?** The eight-week trial supports withdrawing the blanket waiver and testing a smaller overnight footprint in the two highest-loss cities. The fee experiment cannot establish the effect of closing midnight delivery.

[One-page CFO memo](Zippto_CFO_Memo.pdf) · [Business report and 12 SQL answers](Zippto_Business_Report.pdf) · [AI judgment](AI_Judgment.md)

## Findings

| Question | Evidence | Decision |
|---|---|---|
| Do nights cover costs? | 29,343 orders produced ₹14.29 lakh before ₹20.61 lakh in overnight store costs. Contribution was −₹21.52 per delivery. | Pause expansion. Monitor Bengaluru and Mumbai. Test consolidation in Gurugram and Hyderabad. |
| Does free delivery pay? | Night orders per assigned user rose 14.85% while night variable contribution fell ₹12.48 per user (95% CI −₹14.16 to −₹10.80). | Randomly phase out the waiver and track total contribution and retention. |
| Did customers return? | 7,386 of 8,968 night customers bought in multiple weeks. The incremental order effect declined from +0.0252 to +0.0030 per user-week. | Track engagement after withdrawal before attributing a lasting habit to the offer. |
| Did daytime orders shift? | The adjusted difference in changes was −0.033 orders per customer (95% CI −0.089 to +0.022). | Daytime displacement remains uncertain. |
| Will demand cover costs? | The four-week estimate of 14,112 orders falls below the 21,154 break-even threshold at the observed cost and fee mix. | Reforecast after any policy change. |

## Run the standalone dashboard

Use Python 3.13 in the release directory containing `dashboard/public_app.py` and `data/dashboard/`. From PowerShell, run

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r dashboard/requirements.txt
.\.venv\Scripts\python.exe -m streamlit run dashboard/public_app.py
```

Open the local URL printed by Streamlit. The app reads aggregate exports directly. DuckDB and the original transactions are unnecessary for viewing the dashboard.

| Page | What to explore |
|---|---|
| Home | Project context and navigation to the analysis. |
| Executive Overview | Orders, GMV, basket value, contribution per order, repeat rate and punctuality. Drill from city to week. |
| Unit Economics | Revenue, fulfilment expenses, store costs and break-even scenarios. |
| Experiment Lab | Free versus paid delivery, confidence intervals and weekly effects. |
| Customer Behaviour | Repeat purchases, retention cohorts and daytime trends. |
| Demand Forecast | Historical orders, projected demand, uncertainty and model performance. |

The default covers dataset weeks 9–16. Filter by city, contiguous weeks, IST day/night band and experiment group. The public version provides exact customer counts and repeat rates only for whole four-week blocks (1–4, 5–8, 9–12, 13–16) and contiguous combinations of these blocks. Other ranges show those metrics as unavailable. Order and financial measures still use the selected weeks. Experiment estimates, cohort comparisons, daytime analysis and forecasts retain their stated scopes.

## Ask Zippto — interactive data assistant

Open the floating chat button at the bottom-right of any page. The assistant handles questions about orders, GMV, contribution, city performance, the fee experiment, retention and demand forecasting.

- It retrieves validated figures and analysis scopes from the released aggregate exports and metric functions before optionally asking Gemini to explain them.
- It rejects unsupported topics and respects the public customer-count filter boundaries. It does not execute model-generated SQL or read private transaction records.
- If Gemini is unavailable, it returns deterministic answers from the same data. Response labels distinguish generated explanations from fallback answers. Generated text can still misstate a figure, so use the linked analytical reports for verification.

Try asking "Why are night deliveries losing money?", "Which city has the lowest night contribution per order?" or "Did free delivery increase profitability?".

To enable Gemini locally, supply `GEMINI_API_KEY` as an environment variable or through an ignored `.streamlit/secrets.toml` file. Optionally set `GEMINI_MODEL` to a model available to your API account. For deployment, configure these in Streamlit Community Cloud secrets. Never commit keys. The app also works without an API key. Per-session request limits help manage usage but are not an application-wide quota.

## Method and reproducibility

The source is the Zippto Night Owl v1.1 challenge dataset. The 16 weeks span 3 August–22 November 2026. Launch was 28 September 2026 at 00:00 IST. Night covers order placement from 00:00 inclusive to 04:00 exclusive.

1. DuckDB loads the six CSVs and cost sheet. Normalize cities and timestamps, validate repeated transaction identities, remove excess copies and tests, separate cancellations and link negative refund events using the terminal `-R` suffix. The result is 316,981 deliveries.
2. Net GMV deducts linked refunds. The supplied revenue formula uses 22% of original GMV after discounts plus delivery fees. Subtract hourly rider costs, ₹7 packaging per delivery and ₹2,300 per enabled store-night. A full store calendar retains costs even on idle nights.
3. Compare all 42,000 assigned customers, including zero-order users. Use customer-level tests, bootstrap intervals, multiple-testing corrections and baseline-adjusted sensitivity checks. Weekly regressions cluster by customer.
4. Compare four forecasting methods using rolling 7- and 14-day errors. The trailing seven-day mean forecasts 23 November–20 December 2026 from the dataset endpoint. The limited history makes the prediction bands approximate.

The report appendix and [answer table](reports/answer_table.md) pair each answer with its executed SQL. The release includes the [official SQL](sql/05_business_questions.sql) and the analytical source. The dashboard requires only the included aggregate exports. Rebuilding the queries and reports requires an authorized copy of the original challenge files.

To reproduce the analysis, use a separate private working copy. Place the six CSVs, cost sheet and original `questions.md` under `data/raw/`. Install [analysis requirements](requirements-analysis.txt), then run these commands from the working copy:

```powershell
python -m pip install -r requirements-analysis.txt
python -m src.pipeline
python -m src.audit
python -m src.business_questions
python -m src.experiment
python -m src.treatment_effects
python -m src.novelty_analysis
python -m src.daytime_analysis
python -m src.forecast
python -m src.export_public_dashboard
```

The build creates a private DuckDB database and reports that can include source examples and finer-grained results. Keep the working copy private. Review the [release notes](RELEASE_NOTES.md) and [AI usage log](AI_USAGE.md) before sharing the sanitized package.

## Live Dashboard

[Open Zippto Night Owl](https://india-ai-open-irajmp49tb7zadeszykncb.streamlit.app/)
