# Zippto Night Owl — AI judgment

## Where AI helped

I used ChatGPT to plan the analysis and challenge interpretations, and Codex to draft DuckDB queries, Python checks, experiment code and Streamlit components. The financial definitions came from the supplied cost sheet. I used the project’s generated outputs to check the claims in the memo.

## A wrong assumption that would have erased refunds

The initial AI suggestion joined refunds directly to deliveries by order ID. The audit found zero exact matches for 10,128 raw refund rows. An unmatched left join with missing amounts filled as zero would have overstated net GMV and understated the refund rate.

## How I tested the correction

After deduplication, removing only the terminal -R from refund IDs linked 10,005 events to unique deliveries. The checks compared customer, store, rider and city, then tested cumulative refunds against original GMV. No unresolved or excessive refunds remained. Incorporating ₹33,74,553.45 of refunds brought 16-week net GMV to ₹17,62,56,652.75.

## Checks beyond refunds

I compared assigned group counts with the experiment denominator and retained zero-order users. I checked the overnight bill independently as 16 × 56 × ₹2,300. All 896 observed store-nights had orders, so a separate empty-night test checked that an idle store still costs ₹2,300.

## Where judgment mattered

A repeat rate of 85.72% looked persuasive. I separated purchases in one week from returns in later weeks and compared the randomized groups over time. The offer increased engagement during the trial. Whether customers keep ordering after the waiver ends requires a withdrawal test.
