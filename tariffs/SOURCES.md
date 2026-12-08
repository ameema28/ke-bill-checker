# tariffs/SOURCES.md — where every rate comes from

Rule: a rate is only used for a rate check if it is listed here with a source and a "rules as of" date. Everything else on the bill is arithmetic-checked only.

| Version id | What it covers | Official source | Link | Rules as of | Verified against PDF by Amy |
|---|---|---|---|---|---|
| SRO-279-2026-AnnexC | KE residential A-1, non-ToU, < 5 kW: protected + unprotected variable Rs/kWh and fixed Rs/kW/month | S.R.O. 279(I)/2026 dated 12-02-2026, Annex-C "GoP Applicable Schedule of Tariff for K-Electric Consumers" (Ministry of Energy, Power Division) | TODO: paste exact nepra.org.pk PDF link (Tariff → Notifications → 2026 → 02 Feb) | 2026-11-21 | Not yet |
| (supporting) | Same table, NEPRA decision text | NEPRA decision TRF-100, rationalization of tariff of XWDISCOs and K-Electric, 11-02-2026 | https://www.nepra.org.pk/tariff/Tariff/Ex-WAPDA%20DISCOS/2026/TRF-100%20XWDISCOS%20AND%20KE%20RATIONALIZATION%20OF%20TARIFF%2011-02-2026%202935-57.pdf | 2026-11-21 | Not yet |

## Still to confirm from the SRO PDF (Amy, ~15 min)
1. "With effect from" date (news reports say effective from February 2026; until confirmed, rate checks run only for bills from Mar-26).
2. Exact wording of every note under A-1 Residential, including the protected definition and "benefit of one previous slab".
3. Every number in `ke_residential.yaml` against Annex-C.

## Known upcoming change
News reports (Feb 2026) say the CY2026 tariff applies until end-December 2026. Watch NEPRA notifications in January 2027; Jan-27 bills get "Can't check" until a new version is added here.

## Not rate-checked (arithmetic only)
FCA, Uniform Quarterly Adjustment, PHL surcharge, Electricity Duty, Sales Tax, MUCT, LPS. (Possible later check: UQA Sep–Nov 2026 = Rs 0.5194/kWh per S.R.O. 1501(I)/2026 — add a row here first.)

## How to update
New SRO → add a new YAML version (never edit an old one) → add a row above → set the old version's `effective_to` → add golden v2 cases if expected answers change.
