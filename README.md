<div align="center">

# Zippto Night Owl

### Is midnight delivery worth the cost?

A business intelligence project for **India AI Open** exploring the profitability, customer behaviour and long-term potential of overnight grocery delivery.

[![Live dashboard](https://img.shields.io/badge/Explore-Live%20Dashboard-5046E5?style=for-the-badge&logo=streamlit&logoColor=white)](https://india-ai-open-irajmp49tb7zadeszykncb.streamlit.app/)
[![Business report](https://img.shields.io/badge/Read-Business%20Report-20212A?style=for-the-badge)](Zippto_Business_Report.pdf)
[![CFO memo](https://img.shields.io/badge/Read-CFO%20Memo-20212A?style=for-the-badge)](Zippto_CFO_Memo.pdf)

![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![DuckDB](https://img.shields.io/badge/DuckDB-Analytics-FFF000?logo=duckdb&logoColor=black)
![Streamlit](https://img.shields.io/badge/Streamlit-Dashboard-FF4B4B?logo=streamlit&logoColor=white)
![Plotly](https://img.shields.io/badge/Plotly-Visualization-3F4F75?logo=plotly&logoColor=white)
![Gemini](https://img.shields.io/badge/Gemini-Ask%20the%20Data-4285F4?logo=googlegemini&logoColor=white)

</div>

---

## The business decision

Zippto introduced midnight-to-4 AM delivery across four cities and randomly waived the delivery fee for half of its customers. Finance questioned the cost. Growth argued that the service builds a habit.

We analyzed 16 weeks of orders, eight weeks before launch and eight afterward, to quantify the trade-off.

<table>
<tr>
<td width="25%" align="center"><strong>316,981</strong><br>Clean deliveries</td>
<td width="25%" align="center"><strong>29,343</strong><br>Post-launch night orders</td>
<td width="25%" align="center"><strong>−₹6.32 lakh</strong><br>Night contribution</td>
<td width="25%" align="center"><strong>+14.85%</strong><br>Free-delivery order lift</td>
</tr>
</table>

> **Recommendation:** Withdraw the blanket free-delivery waiver, pause expansion, and test a smaller overnight footprint in Gurugram and Hyderabad. Monitor Bengaluru and Mumbai against store-level break-even. The randomized experiment evaluates the fee waiver; it cannot identify the causal effect of launching or closing midnight delivery.

## Key findings

| Area | Finding | Business implication |
|---|---|---|
| Unit economics | Night CM/order **−₹21.52** versus day **+₹97.17** | Current overnight costs exceed contribution |
| City performance | Hyderabad **−₹52.14/order**, Gurugram **−₹50.65/order** | Evaluate consolidation in the highest-loss locations |
| Experiment | Orders/user **+14.85%**, night variable CM/user **−₹12.48** (95% CI −₹14.16 to −₹10.80) | Additional volume did not cover the waiver's cost |
| Engagement | **85.72%** of night buyers ordered at least twice; incremental order effect declined from +0.0252 to +0.0030 orders/user-week | Repeat engagement exists, but persistence after withdrawal is untested |
| Daytime behaviour | Adjusted difference in daytime changes **−0.033 orders/customer** (95% CI −0.089 to +0.022) | Cannibalization remains inconclusive |
| Forecast | **14,112** expected orders versus **21,154** required to break even over four weeks | Existing demand falls short under unchanged operations |

## Explore the dashboard

The [live application](https://india-ai-open-irajmp49tb7zadeszykncb.streamlit.app/) opens with a minimal landing page and dedicated analytical views.

| Page | What it covers |
|---|---|
| Executive Overview | Orders, GMV, AOV, contribution, repeat rate, on-time delivery and city-to-week drill-down |
| Unit Economics | Revenue and cost breakdown, city profitability, break-even and sensitivity |
| Experiment Lab | Randomization diagnostics, treatment effects, confidence intervals and novelty decay |
| Customer Behaviour | Repeat purchases, retention cohorts and daytime purchasing patterns |
| Demand Forecast | Historical demand, 28-day forecast, prediction bands and projected contribution |

### Ask Zippto

The floating chat widget is available on every page. Ask questions such as:

- Why are night deliveries losing money?
- Which city has the lowest night contribution per order?
- Did free delivery increase profitability?
- How far is projected demand from break-even?

The assistant retrieves validated aggregate metrics and scopes before optionally sending them to Gemini for explanation. It refuses unsupported topics, respects public filter boundaries and never executes model-generated SQL. If Gemini is unavailable, deterministic answers remain available. Generated wording can still misstate figures, so the official answer table remains the reference for validation.

## Analysis architecture

```mermaid
flowchart TD
    A[Challenge CSVs and cost sheet] --> B[DuckDB ingestion and audit]
    B --> C[Normalized deliveries and linked refunds]
    C --> D[SQL analytics and Python statistics]
    D --> E[Validated aggregate exports]
    D --> F[SQL answers and business report]
    E --> G[Streamlit and Plotly dashboard]
    E --> H[Ask Zippto retrieval]
    H --> I[Optional Gemini explanation]
```

| Stage | Approach |
|---|---|
| Data quality | Normalize city aliases and timestamps to IST before deduplication; link negative refund events using the terminal `-R` convention |
| Unit economics | Net revenue = 22% × (original GMV − discount) + delivery fee; deduct rider, packaging and every enabled store-night cost. Refunds are tracked separately in net GMV |
| Experiment | Intention-to-treat over all 42,000 assigned customers; balance checks, customer-level confidence intervals and bootstrap, multiple-testing corrections and baseline-adjusted sensitivity |
| Weekly behaviour | Customer-clustered regression and cohort retention to evaluate changes over time |
| Forecast | Four simple models compared with 7- and 14-day rolling validation; trailing seven-day average selected and simulated prediction intervals reported |

**Study window:** 3 August–22 November 2026. Launch: 28 September 2026, 00:00 IST. Night is the interval 00:00 inclusive to 04:00 exclusive.

## Submission and evidence

| Deliverable | Location |
|---|---|
| Executive report and all 12 SQL answers | [Business report PDF](Zippto_Business_Report.pdf) |
| Decision and risks | [One-page CFO memo](Zippto_CFO_Memo.pdf) |
| Official answers | [Answer table](reports/answer_table.md) · [SQL queries](sql/05_business_questions.sql) |
| Data cleaning and quality | [Audit](reports/data_quality_audit.md) · [Reconciliation](reports/cleaning_reconciliation.md) |
| Unit economics | [Financial analysis](reports/unit_economics.md) |
| Experiment | [Randomization](reports/randomization_checks.md) · [Treatment effects](reports/treatment_effects.md) · [Novelty and retention](reports/novelty_analysis.md) |
| AI judgment | [AI judgment](AI_Judgment.md) · [Development and verification log](AI_USAGE.md) |
| Deployment limitations | [Release notes](RELEASE_NOTES.md) |

## Run locally

The public dashboard runs entirely on its included aggregate exports. No DuckDB database or raw transactions are required. Use Python 3.13 and run from the repository root.

```powershell
git clone --branch release https://github.com/siddheshakolkhedkar/India-AI-open.git
cd India-AI-open
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r dashboard/requirements.txt
.\.venv\Scripts\python.exe -m streamlit run dashboard/public_app.py
```

<details>
<summary>Optional Gemini setup</summary>

Supply `GEMINI_API_KEY` as an environment variable or in an ignored local `.streamlit/secrets.toml` file. Optionally configure `GEMINI_MODEL` to a model available to your API account. On Streamlit Community Cloud, use the app's Secrets settings. Never commit credentials. Per-session request limits help manage usage and do not constitute an application-wide quota.

</details>

<details>
<summary>Reproduce the analytical pipeline</summary>

Use a separate private working copy and an authorized copy of the Zippto Night Owl v1.1 challenge dataset. Place the six CSVs, cost sheet and original `questions.md` under `data/raw/`.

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

The pipeline creates a private DuckDB database and reports that may contain source examples or fine-grained results. Keep those outputs private and review release exports before sharing.

</details>

## Repository guide

```text
dashboard/             Streamlit pages, metric helpers and chatbot
data/dashboard/        Reviewed aggregate datasets for deployment
sql/                   Ingestion, cleaning and business analysis SQL
src/                   Analytical pipeline, statistics and forecasting
reports/               Validated answers and supporting analysis
.streamlit/            Streamlit configuration
requirements-analysis.txt
Zippto_Business_Report.pdf
Zippto_CFO_Memo.pdf
AI_Judgment.md
AI_USAGE.md
RELEASE_NOTES.md
```

## Data scope and limitations

- The default dashboard scope is weeks 9–16. Filters cover city, contiguous weeks, IST day/night band and experiment arm.
- To reduce disclosure risk, exact customer counts and repeat rates are available only for four-week blocks (1–4, 5–8, 9–12, 13–16) and contiguous combinations of them. Other ranges retain exact order and financial KPIs but mark customer metrics unavailable.
- Experiment estimates, cohort comparisons, daytime analysis and forecasts retain their stated scopes. Night adoption is self-selected, and the forecast uses only 56 post-launch days. Prediction intervals are approximate and assume unchanged operations and offer policy.
- The public package excludes raw orders, private database files and customer activity patterns. Review the [release notes](RELEASE_NOTES.md) for remaining aggregate disclosure considerations.

---

<div align="center">

**Zippto Night Owl** · India AI Open · Data Analytics

[Live dashboard](https://india-ai-open-irajmp49tb7zadeszykncb.streamlit.app/) · [Report](Zippto_Business_Report.pdf) · [CFO memo](Zippto_CFO_Memo.pdf)

</div>
