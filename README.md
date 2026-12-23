# Public Spend PL

A read-only portal on who gets Polish public money: companies from the court register (KRS), public
tenders (TED and BZP) and EU funds, built on public sources for anyone checking a company or a buyer.

**Status:** Active, work in progress. Last substantive change: 2026-12-23. The full register run
and the history from 2021 are not loaded yet.

![Overview page: totals per source, with a warning that one source is behind](docs/images/overview.png)

![Data page: rows loaded, published, dropped and unreadable per source](docs/images/data-page.png)

Screenshots taken on 2026-12-23 from a partial load served by `python -m public_spend.portal`: BZP
was still loading (hence the warning) and the register was a sample, so no figure is final.

## Architecture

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

## The pipelines

- **One code path.** The daily run and the backfill from 2021 use the same collectors, filter, files
  and checks ([daily.py](public_spend/pipeline/daily.py),
  [backfill.py](public_spend/pipeline/backfill.py)).
- **Resumable and idempotent.** A partition is finished when its file exists. Files are written
  aside, synced and renamed, so a killed run leaves no partial file and a rerun goes on.
- **Counts that reconcile.** A run manifest holds, per source, what the publisher listed, what was
  parsed, kept, dropped by reason and unreadable. A file whose counts do not add up is not written.
- **No silent gaps.** A short day or an unknown notice format fails visibly; `gaps` lists every day
  still missing, with the reason.
- **Bad data does not replace good.** A held month, a failed dbt test or a source losing more than
  20% of its published rows leaves the published files as they are.
- **Polite to sources.** A request rate and backoff per source; a refusal (HTTP 403) stops it.
- **Privacy at the boundary.** Writers accept only records built by the
  [privacy filter](public_spend/privacy/), and logs hold no parsed values.

## What is left out, and why

- **Natural persons and sole traders.** A party is dropped unless a rule on its name or register
  legal form takes it for a legal entity; of a dropped party only the drop is counted. So buyer
  totals are lower than what was spent. The name rules can be wrong ([known gaps](#known-gaps)).
- **Street addresses and persons named in register extracts.** Not in the field allowlist. Company
  names that contain a surname stay.
- **Tender and project titles.** Free text can name people. Awards link to the official notice.
- **Response bodies.** Never written to disk.
- **Links by name.** A match on name alone is a guess while the register is incomplete, so it is
  computed but not published.
- **Some amounts from totals.** TED framework ceilings, implausibly large values, repeats and exact
  BZP copies of TED awards are not added up. BZP does not mark frameworks ([rules](docs/DATA_MODEL.md#rules-for-totals)).

## Other places to look

The official sites each publish one kind of data: the
[KRS search](https://wyszukiwarka-krs.ms.gov.pl/) (register), [TED](https://ted.europa.eu/) (EU
notices), [e-Zamowienia](https://ezamowienia.gov.pl/) (BZP notices) and
[Mapa Dotacji](https://mapadotacji.gov.pl/) (EU projects, with more past periods than here).
[Rejestr.io](https://rejestr.io/) already combines register data with EU grants and state aid, and
also covers persons, their connections and financial statements (as its site said on 2026-12-23).

This project is narrower. It covers tender awards and EU grants in one place (grants are not yet
linked to companies), aims to leave persons out, states what its totals omit, and publishes the
whole pipeline as code.

## Quick start

Requires [uv](https://docs.astral.sh/uv/) and Linux x64. In a clone of this repository, this builds
the portal on invented companies and notices. It sends no request to any data source (uv itself
downloads Python and packages).

```sh
export PUBLIC_SPEND_DATA_DIR="$PWD/data/demo"
uv run python -m public_spend.demo
uv run python -m public_spend.portal
```

Open <http://127.0.0.1:8000/> and search for `Testowa`. The portal is in Polish. To start over,
delete `data/demo`. Use another data
directory for real data, or invented and fetched rows mix. Real data: see [Operations](docs/OPERATIONS.md#daily-run); the first daily run
takes hours.

## Configuration

Environment variables; there is no `.env.example`.

| Variable | Used by | Meaning |
|---|---|---|
| `PUBLIC_SPEND_DATA_DIR` | every command | directory of landing files, manifests and databases |
| `PUBLIC_SPEND_CONTACT_URL` | portal | address for error reports, shown on the data page |
| `PORTAL_PORT` | Compose | local port of the portal |
| `PUBLIC_SPEND_DENYLIST` | gates | private list of strings that must never be committed |

## Testing

```sh
uv run pytest
uv run ruff check .
```

Tests use small artificial data and fake transports. `uv run python -m gates check` adds secret,
personal data and file checks over every commit; it needs the contributor
[setup](AGENTS.md#setup).

## Deployment

Not deployed; local only. [compose.yaml](compose.yaml) runs the portal and the daily job from one
image on any Linux host with Docker:

```sh
docker compose up -d --build
```

This starts fetching from the live sources. Scheduling and the reverse proxy a public address needs
are in [Operations](docs/OPERATIONS.md#containers).

## Docs

- [Operations](docs/OPERATIONS.md): daily run, backfill, containers, per-source commands, exit codes.
- [Data model](docs/DATA_MODEL.md): published tables, links and rules for totals.
- [Data sources](docs/DATA_SOURCES.md): publishers, terms, limits and attribution.

## License

[MIT](LICENSE) for the code. The data keeps the terms of its sources.

## Known gaps

- The full KRS run is not finished, so most awards have no company page to link to.
- The backfill from 2021 has not been run.
- The EU Funds lists give no NIP, so no grant has a confirmed link and company pages show none.
- Buyers cannot be searched; they are reached from awards and the overview.
- The reuse terms of BZP are unclear ([details](docs/DATA_SOURCES.md#bzp)).
- The filter keeps a person joined to a company name before its legal form, and trusts the
  publisher when it calls a buyer a public body.
- It also keeps a name that opens like a public body, foundation or cooperative even when a
  person's name follows, so a sole trader with such a trade name passes.
- The web app has no TLS, rate limit or thread limit of its own.
- The containers were checked with artificial data only, not against live KRS or BZP.
- Hosted CI has not run yet; no check enforces source file length.
