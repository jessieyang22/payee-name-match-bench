# payee-name-match-bench

An open benchmark for business name matching in bank account verification, built on 7,017 real legal name / trade name pairs from NYC public records.

## Why this exists

[GrailPay](https://www.grailpay.com/) is a New York risk and data network for B2B payments. It raised a $10.5M Series A led by MissionOG on June 25, 2026 ([GrailPay announcement](https://www.grailpay.com/blog-post/grailpay-raises-10-5m-to-build-the-trust-layer-for-agentic-instant-payments)). Its Account Intelligence API can run a `name_match` check that compares the name a client sends with the account holder name on file and returns `yes`, `no`, or `not_available` plus a `name_match_score` from 0.00 to 1.00. The docs say a score "Near `1.00` = strong match. Around `0.80` = minor differences." An organization identity takes a `name` and an optional `alternate_name`, and the guarantee payee takes a `business_name` and a `trading_name` ([GrailPay developer docs](https://docs.grailpay.com/llms-full.txt)).

That design points at a real problem. A business bank account is opened in the legal name ("AR KLEAN LLC"). The AP team paying it often only has the trade name from the invoice ("CRISP CLEANERS"). How often does a string matcher bridge that gap, and how often does it also say yes to the wrong business?

I couldn't find a public dataset that answers this for US small businesses, so I built one.

## Data

- Source: NYC Department of Consumer and Worker Protection, [Legally Operating Businesses](https://data.cityofnewyork.us/Business/Legally-Operating-Businesses/w7w3-xahh) (NYC Open Data, dataset `w7w3-xahh`), pulled 2026-12-14 UTC.
- Rows: 57,330 premises licenses. Each license lists the holder's legal name and, when it has one, its DBA / trade name.
- Kept columns: legal name, trade name, business category, and the record id. No phone numbers or addresses are saved.
- Positive pairs: every (legal name, trade name) pair with a real trade name, deduplicated across sites and with placeholders like "N/A" removed. 7,017 pairs.
- Random negatives: 7,017 pairs of a legal name with another business's trade name.
- Hard negatives: 4,862 pairs of a legal name with the trade name of a different business in the same license category that shares at least one word with it (for example two different home improvement contractors with "CONSTRUCTION" in their names). A negative is never built from a trade name that the legal entity itself also uses.
- The raw CSV is not committed. `python3 -m bench.fetch` rebuilds it from the public API.

## Matchers

All return a 0 to 1 score so they line up with `name_match_score`.

| Matcher | What it does |
|---|---|
| `exact` | case-insensitive string equality |
| `normalized_exact` | equality after dropping legal-form words (LLC, INC, CORP, THE), store numbers, punctuation, and expanding "&" and a few abbreviations |
| `jaro_winkler` | character similarity on the normalized names |
| `token_sort` | sorted-word sequence ratio |
| `token_containment` | share of the shorter name's words found in the longer name |
| `idf_containment` | containment with each word weighted by how rare it is across all 57,330 licenses, so "DELI" counts for little and "ZABAR" for a lot |
| `acronym` | 1.0 when one name is the initials of the other ("CRS" vs "Collection Recovery Services, Inc") |
| `combined_idf_plus_acronym` | max of the two above |

## Results

Full numbers are in `results/summary.json`, `results/threshold_curves.csv`, and `results/categories.csv`.

**1. Most real trade names share no word with the legal name.** After normalizing, the 7,017 true pairs split like this:

| Pair type | Pairs | Share |
|---|---|---|
| Share no word ("117 MORNINGSIDE INC." / "SHELL") | 4,037 | 57.5% |
| Share at least one word ("NICHE INDUSTRIES LLC" / "The Niche Shop") | 2,166 | 30.9% |
| Identical after normalizing ("REPAIR WIZ, INC" / "repair wiz") | 491 | 7.0% |
| Identical as typed | 323 | 4.6% |

So if only the trade name is sent, at least 57.5% of true pairs cannot pass any matcher that compares strings, however it is tuned. The acronym rule rescues 21 of them (0.3%).

**2. At the 0.80 line, the best simple matchers pass about a fifth to a quarter of true pairs.** Share of pairs scoring 0.80 or higher:

| Matcher | True pairs passing | Random wrong pairs passing | Same-category wrong pairs passing | AUC vs random |
|---|---|---|---|---|
| exact | 4.6% | 0.00% | 0.00% | 0.523 |
| normalized_exact | 11.6% | 0.00% | 0.08% | 0.558 |
| jaro_winkler | 27.5% | 0.06% | 6.60% | 0.711 |
| token_sort | 15.0% | 0.01% | 1.05% | 0.731 |
| token_containment | 19.8% | 0.00% | 2.10% | 0.703 |
| idf_containment | 19.9% | 0.00% | 2.10% | 0.704 |
| combined_idf_plus_acronym | 20.2% | 0.00% | 2.10% | 0.705 |

Normalizing alone more than doubles the exact-match pass rate (4.6% to 11.6%) with almost no wrong passes. Jaro-Winkler passes the most true pairs at 0.80 (27.5%) but also passes 6.6% of the same-category look-alikes, about three times the word-based matchers' 2.1%. Lowering Jaro-Winkler to 0.60 lifts true passes to 45.6% but lets through 9.6% of random and 50.4% of same-category wrong pairs (`results/threshold_curves.csv`).

**3. About one in nine trade names doesn't identify a single business.** 230 normalized trade names are used by two or more different legal entities, and 805 of the 7,017 true pairs (11.5%) use one of them. The most shared are BP (34 entities), 7-Eleven store names, Metro by T-Mobile (18), T-Mobile (15), Boost Mobile (14), and Key Food (13). These are franchisees and dealers. For those payees, a match on the trade name says the brand is right but cannot say which franchisee owns the account.

**4. It varies by category.** Share of true pairs that share no word, for categories with 100+ pairs: Tobacco Retail Dealer 67.2%, Electronic & Home Appliance Service Dealer 62.2%, Stoop Line Stand 61.7%, Secondhand Dealer - General 61.1%, Home Improvement Contractor 56.0%, Dealer In Products For The Disabled 38.6% (`results/categories.csv`).

## What this suggests for a name check

- Send the legal name as `name` and the trade name as `alternate_name` whenever both are known, and score against both. Results 1 and 3 say the trade name alone is usually not enough.
- Normalize legal-form words and store numbers before scoring. That step is cheap and moved exact matching from 4.6% to 11.6% here.
- Weight shared words by rarity before trusting a partial match. Character similarity at the 0.80 line let through three times as many same-category wrong pairs as word-based scoring.
- Treat franchise and carrier-dealer brands as a known ambiguous class.

This is about how inputs reach any name matcher. I did not call GrailPay's API (it needs a client key), so nothing here measures GrailPay's own `name_match`. The bench is built so that could be done: swap any scorer into `bench/evaluate.py`.

## How to run

Python 3.9+, standard library only.

```
python3 -m bench.fetch data/dcwp_premises.csv     # pull public data (~57k rows)
python3 -m bench.evaluate data/dcwp_premises.csv results
python3 -m bench.check "AR KLEAN LLC" "CRISP CLEANERS"
python3 -m unittest discover -s tests -t .
```

## Limits

- NYC DCWP licenses skew to retail, contractors, and other licensed trades. Large B2B suppliers are underrepresented.
- The legal name on a license is assumed to be the bank account name. Real accounts can be titled differently, which would make the gap larger, not smaller.
- Hard negatives are chosen to share a word with the legal name, so their wrong-pass rates are a stress test, not a base rate.
- Some different license holders may be related companies under common ownership. Those would show up as hard negatives that are actually fine to pay.

## License

Code is MIT. The underlying data is NYC Open Data and is not redistributed here. See the [NYC Open Data terms of use](https://opendata.cityofnewyork.us/overview/#termsofuse).
