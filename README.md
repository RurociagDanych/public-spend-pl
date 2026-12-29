# Public Spend PL

[![CI](https://github.com/RurociagDanych/public-spend-pl/actions/workflows/ci.yml/badge.svg)](https://github.com/RurociagDanych/public-spend-pl/actions/workflows/ci.yml)

**Live portal (in Polish): <https://przetargownik.cytr.us>**

How do Polish public buyers run their tenders: how many offers they get, why tenders are cancelled,
what comes back, and when they buy again?

**Status (2026-12-27):** Active, work in progress. Tender history from 2021-01-01 is loaded
([coverage](docs/DATA_MODEL.md#coverage-since-2021)); the load of the company register is not finished.

## Results

Data to 2026-12-26; SQL for each number, except those on checking the amounts, is in
[docs/RESULTS.md](docs/RESULTS.md). BZP is the Polish bulletin of public tenders and TED the EU one.
A lot is a part of a tender awarded on its own. A CPV code is the EU code for what is bought.

- **Size since 2021:** 2.07 million awards from BZP and TED, 1.5 million lot results from BZP (only
  BZP has them), 24,457 buyers in the portal.
- **What comes back** (BZP, results of the last 36 months). The same buyer announces the same CPV code
  again within 90 days, which does not prove that it is the same purchase:
  - after all offers were over budget: 77% (17,948 of 23,373);
  - after no offers: 64% (7,981 of 12,431);
  - after an ordinary award, for comparison: 25% (62,422 of 247,196).
- **Yearly purchases:** a simple rule named the date within 30 days for 66% of 9,022 purchases in 2026
  (5,934; the year was not over). The thresholds were chosen while looking at the same data, so it can
  be a little too good.
- **One buyer:** from 20 procedures up, its page compares it with similar procedures of others: 4,671
  of 15,685 buyers with results.
- **Outside check:** [Atlas Przetargow](https://atlasprzetargow.pl/blog/ile-ofert-wplywa-w-przetargu-publicznym)
  published its own offer statistics of BZP. Awarded lots with 1 to 50 offers:

  | Period | Lots here / there | Mean offers here / there | One offer here / there |
  |---|---|---|---|
  | 2025 | 219,332 / 219,410 | 2.96 / 2.96 | 35.7% / 35.8% |
  | 2026 to 10 September | 139,231 / 136,789 | 3.16 / 3.16 | 33.3% / 33.3% |

- **Checking the amounts:** comparing yearly sums with the reports of the public procurement office
  (UZP) led to two faults in the source notices:
  - BZP, October to December 2022: 3,096 amounts were exactly 100 times the price of the chosen offer.
    They were replaced by that price, which took the BZP sum of 2022 from 248.7 to 97.9 bn PLN.
  - TED, 24 February to the end of April 2026: many large amounts, some contradicted inside their own
    notice.

  319 doubtful amounts are left out of the sums and listed on the portal. A daily check now alerts on
  such a jump. Replayed on 2021 to 2026, it fires on the first day of the BZP fault and the second of
  the TED fault, and at no other time; its thresholds were chosen on these two faults. The sums still
  differ from those of UZP, for BZP 2024 by 36%, in part for reasons we cannot explain
  ([live comparison](https://przetargownik.cytr.us/jakosc)).

```mermaid
xychart-beta
    title "Announced again within 90 days, % (data to 2026-12-26)"
    x-axis ["Over budget", "No offers", "Ordinary award"]
    y-axis "%" 0 --> 100
    bar [77, 64, 25]
```

A model meant to predict construction lots with no offer
[failed its confirmation test](docs/RESULTS.md#a-negative-result-predicting-lots-with-no-offer), so
the portal does not use it.

## The portal

The portal is in Polish. Beside the pages of buyers it lists:

- open tenders of BZP with their current deadline, by branch, voivodeship, word and time left. A line
  under a tender compares how often its buyer got one offer or cancelled with similar tenders;
- the newest awards of BZP and TED, and failed tenders that may come back.

The pictures show real data as of 2026-12-26 for one municipality.

![Buyer page: how tenders of one municipality end, beside similar tenders](docs/images/buyer-outcomes.png)

![Buyer page: what may come back and when the municipality usually buys](docs/images/buyer-returns.png)

## Architecture

KRS is the Polish court register of companies.

```mermaid
flowchart LR
    S["KRS, TED, BZP,<br>EU Funds lists"] --> C["Collectors<br>paced, retried"]
    C --> F["Privacy filter<br>field allowlist"]
    F --> L[("Landing files<br>one per partition")]
    L --> Q{"File and<br>month checks"}
    Q --> D["dbt on DuckDB<br>staging, link, marts"]
    D --> G{"Data tests,<br>publish guard"}
    G --> P[("portal.duckdb")]
    P --> W["Web app<br>read only"]
```

The daily run and the backfill share one code path. Reruns resume. Counts must reconcile, missing
days are listed, and a failed check leaves the published files as they are
([operations](docs/OPERATIONS.md#daily-run)).
A sudden jump of large whole amounts in TED or BZP raises an [alert](docs/OPERATIONS.md#amounts-that-look-wrong).

## Privacy boundary

- The landing files, the marts and the portal hold only records built by the
  [privacy filter](public_spend/privacy/). Logs hold no parsed values.
- By default no response body is written to disk. The operator can choose to keep the original BZP and
  TED notices privately on their own machine. These name persons and hold contact data, so the files
  are readable by their owner only, and nothing publishes them or loads them into the database. To
  delete them, remove the `originals` directory ([how](docs/OPERATIONS.md#original-notices)).
- A party named with a first name and surname is masked before it is landed. The mask cannot be undone
  from the landed data; kept originals still hold the name.
  Companies and public bodies are stored in full, a possible sole trader under a trade name without
  numbers. The rules read names, so they can be wrong ([rules](docs/DATA_MODEL.md#privacy-rules)).
- Street addresses, persons named in register extracts, and titles of awards and projects are not
  landed. The title of a BZP tender is; it is left empty when it may name a person or holds contact
  data, and published only while the tender is open ([rules](docs/DATA_MODEL.md#open-tenders)).

## Quick start

Requires [uv](https://docs.astral.sh/uv/) and Linux x64. This builds the portal on invented companies
and notices. It sends no request to any data source (uv itself downloads Python and packages).

```sh
export PUBLIC_SPEND_DATA_DIR="$PWD/data/demo"
export PUBLIC_SPEND_CONTRACTORS=show
uv run python -m public_spend.demo
uv run python -m public_spend.portal
```

Open <http://127.0.0.1:8000/> and search for `Testowa`. Without the second variable the portal, which
calls itself "Przetargownik", leaves out [everything about contractors](docs/OPERATIONS.md#portal). For real
data use another data directory
([daily run](docs/OPERATIONS.md#daily-run), the first takes hours; [containers](docs/OPERATIONS.md#containers)).
The daily run is scheduled, and the public portal runs without the second variable.

Tests use small artificial data: `uv run pytest` and `uv run ruff check .`. CI is set up to run
`uv run python -m gates check` on pull requests ([contributing](CONTRIBUTING.md)).

## Other places to look

As seen on 2026-12-27. Buyer profiles and forecasts exist elsewhere. What is different here is open
code, a stated method and a stated error.

- [Atlas Przetargow](https://atlasprzetargow.pl/): buyers, offer counts, an open dataset.
- [PrzetargHub](https://przetarghub.pl/) and [biznes-polska.ai](https://biznes-polska.ai/): forecasts of
  recurring tenders; no accuracy found on their open pages.
- [Oferentia](https://oferentia.pl/): price forecasts with published accuracy, alerts on repeated tenders.
- [Rejestr.io](https://rejestr.io/): register data with EU grants and state aid (seen on 2026-12-23).
- Official sites: [KRS](https://wyszukiwarka-krs.ms.gov.pl/), [TED](https://ted.europa.eu/),
  [e-Zamowienia](https://ezamowienia.gov.pl/) (BZP), [Mapa Dotacji](https://mapadotacji.gov.pl/) (EU grants).

## How it was made

AI coding agents wrote and reviewed most of the code in separate sessions; the owner set the goals, the
privacy and publishing rules, and approved the design of the buyer page; every change passed the checks
of this repository.

## Known gaps

- The full KRS run is not finished, so most awards have no company page to link to.
- 11% of BZP lots of the last 36 months are left out of the buyer pages, and they have one offer more
  often (51% against 33%, data to 2026-12-26).
- Because of the difference from UZP [above](#results), the overview and the buyer pages show numbers
  of awards, not sums ([rules for totals](docs/DATA_MODEL.md#rules-for-totals)).
- Some BZP results link to no contract notice ([shares by year](docs/DATA_MODEL.md#coverage-since-2021)).
- The EU Funds lists give no tax number, so no grant is linked to a company.
- The reuse terms of BZP are unclear ([details](docs/DATA_SOURCES.md#bzp)).
- A person can still pass the filter, a linked official notice can show a name masked here, and some
  companies are stored without numbers ([remaining risk](docs/DATA_MODEL.md#remaining-risk)).
- The web app has no TLS or rate limit of its own.
- The containers were checked with artificial data only, not against live KRS or BZP.
- No check enforces source file length.

## Docs and license

[Results](docs/RESULTS.md), [operations](docs/OPERATIONS.md), [data model](docs/DATA_MODEL.md),
[data sources](docs/DATA_SOURCES.md), [contributing](CONTRIBUTING.md), [security](SECURITY.md).
The code is under [MIT](LICENSE). The data keeps the terms of its sources.
