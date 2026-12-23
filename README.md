# Public Spend PL

A read-only portal on Polish companies, public tenders and EU funds, built on public sources.
Work in progress. KRS, BZP, TED and EU Funds have collectors, a dbt project on DuckDB links their
parties to register companies and builds the tables of the portal, and a small web app shows them.

## Setup

Requires [uv](https://docs.astral.sh/uv/) and Linux x64.

```sh
git config user.name RurociagDanych
git config user.email 98613664+RurociagDanych@users.noreply.github.com
uv run python -m gates setup --denylist <path-to-private-denylist>
```

Setup enables the versioned hooks and downloads the pinned, checksum-verified gitleaks.

## Check

```sh
uv run python -m gates check
```

Runs ruff, the tests, and the gates over every commit. CI runs the same command.

## Daily run

```sh
PUBLIC_SPEND_DATA_DIR=<data-directory> uv run python -m public_spend.pipeline daily
```

Refreshes the KRS numbers of the new bulletins, lands the missing TED and BZP days (and the last
seven BZP days again), lands a changed EU Funds list, then builds, tests and publishes the
[marts](#marts). The first run on an empty directory fetches twelve months, which takes hours.
A TED or BZP day of the last 14 that was listed as empty is asked for again.

A source that fails does not stop the others: the portal keeps its older data and, after a few days
(longer for KRS and EU Funds), says on its pages how old it is. A source is `deferred`, which is no
failure, while another command holds its lock, such as `krs run`, which reads the bulletins itself.
So only one process at a time sends requests to KRS. A day or file whose request is refused or
whose check fails is named with the reason and the others go on; after five refused in a row the
source is left. After an HTTP 403 or 429 the source gets no
request from the daily run for 6 hours.

| Exit | Meaning |
|---|---|
| 0 | every source fetched or deferred, and published |
| 1 | a source or the build failed; see the log and the run manifest |
| 2 | wrong arguments or no data directory |
| 6 | another daily run is active |

`pipeline/runs/<start time>.json` in the data directory is the manifest of a run: per source the
status, the partitions written and missing, and the counts `source` (notices, list rows or bulletin
numbers the publisher listed), `parsed`, `kept`, `dropped` by reason and `errors`.
`pipeline/manifest/<source>/` holds the same counts per landing file. `source` equals
`parsed + errors`; in EU Funds and KRS each parsed row is `kept` or `dropped`, while a TED or BZP
notice can give several rows. Files landed before the counts existed are listed as `unverified`;
`--replace` fetches them again.

A new file is not written when its counts do not reconcile, more than 3 and more than 5% of its
records are unreadable, or a refetch lists less than half as much as before. The marts are not
published when a test fails or a source would lose more than 20% of its published rows; the old
files stay online. If such a loss is right, delete `portal.duckdb` and run again; if a bad landing
file caused it, delete that file.

## Backfill

```sh
export PUBLIC_SPEND_DATA_DIR=<data-directory>
nohup uv run python -m public_spend.pipeline backfill --from 2021-01-01 >> backfill.log 2>&1 &
uv run python -m public_spend.pipeline gaps --from 2021-01-01
```

Loads every TED and BZP day of a range (`--to`, by default yesterday; `--source` for one source)
with the collectors, filter, files and checks of the daily run. It takes about 15 to 20 hours,
nearly all of it for BZP, and under 2 GB of disk. A build over all these years peaks near 1.7 GB of
memory and takes about 4 minutes on two cores. Stop it at any time: the same command goes on where
it stopped, and asks again for every day that is missing. `gaps` lists those days with the reason
and sends no request; both exit 1 while there is one. `--replace` fetches published days again, from the start of the range each time.

Days are fetched into `backfill/` of the data directory and published one month at a time, when the
month passes: the days list as many notices as the source counts for them, at most 5% of the awards
lack a date, buyer, winner, number or CPV, the awards per notice do not collapse, and the drop share and the share without a value stay
near those of the last month published before. A held month is reported and leaves the published files as they
are. Look at `pipeline/backfill/<source>/<month>.json`; then run again with `--replace` for a wrong
count, or with `--accept <YYYY-MM>` when the change is in the source.

It may run beside the daily run, which it waits for, but not beside another command or data
directory that asks TED or BZP: they would not share the request rate. The next daily run, or
`python -m public_spend.marts`, puts the new days in the portal.

In a container: `docker compose run -d -T job python -m public_spend.pipeline backfill`.

## Containers

```sh
docker compose up -d --build
```

`web` serves the portal on `127.0.0.1:8000` (`PORTAL_PORT` changes it) and `job` does one daily run;
both use one image, run as a non-root user and share the `data` volume. The portal answers 503 until
the first run has published. Schedule later runs with cron, after 02:00 UTC, when the day before is
over in UTC and in Poland:

```cron
30 3 * * * cd <checkout> && docker compose run --rm -T job
```

## Fetch

```sh
PUBLIC_SPEND_DATA_DIR=<data-directory> uv run python -m public_spend <krs|eu_funds|bzp|ted>
```

Filtered rows land in compressed files, one per source and day, number range or list file. A rerun skips
finished partitions; `--replace` fetches them again. A new file passes the checks of the
[daily run](#daily-run). Response bodies are never written to disk.

## EU Funds

```sh
PUBLIC_SPEND_DATA_DIR=<data-directory> uv run python -m public_spend eu_funds
```

Lands the newest project list of 2014-2020 and of 2021-2027, one file each, named after the dataset,
its data date and the file number; an unchanged list is not downloaded again. Each file is a full
list: load only the newest one of a dataset. A `project` row holds `value` and `eu_amount` in
`currency`, and the voivodeships where the project is carried out. The `rows` counter equals the
project rows plus the `drops` counts plus the `rows_unreadable` counter (rows naming no
beneficiary). The lists give no NIP, so a company without a legal form in its name is dropped. A
local government listed with its unit (`Gmina X / its school`) is stored as the local government
only. Schools and preschools listed alone are dropped, because natural persons can run them. The
source file is held in memory only; the run needs about 0.5 GB.

## TED

```sh
PUBLIC_SPEND_DATA_DIR=<data-directory> uv run python -m public_spend ted
```

Lands the award notices of Polish buyers of the last 365 finished days, one file per publication
day, with one row per winner and lot. Notices since late 2022 can be eForms XML; older ones use the
`TED_EXPORT` forms F03, F06, F21, F22, F25, T02 and 18 (defence). F13, a design contest, awards no
contract. A day with a notice of any other kind is not written. Older forms rarely state the NIP of
a party, so fewer of their rows are linked by an identifier. A rerun resumes and adds the days that are new. A row of a
joint tender carries the value only once: join its parties by `publication_number` and
`tender_id`. A row whose `changes_notice` is set corrects an earlier notice, which stays stored.
Each winner of a `framework` agreement can carry the same ceiling, so the [marts](#marts) never add
framework values up, and they leave out corrected notices.

## BZP

```sh
export PUBLIC_SPEND_DATA_DIR=<data-directory>
uv run python -m public_spend bzp
uv run python -m public_spend bzp --last 7 --replace
uv run python -m public_spend.bzp report
```

The first command lands the contract and result notices of the last 365 finished days, one file per
publication day in UTC, at 24 requests a minute: about three hours. A rerun resumes it. A day whose
list differs from the statistics of the publisher, or holds a notice of another day, is not written;
the run goes on and exits 1, and the next run asks for that day again. Run the second command nightly to fetch the last seven days again.
A contract notice is kept as first published, so a deadline may have changed later.

Result notices give one `award` row per lot and winner and one internal `lot_outcome` row per lot,
also for cancelled lots and dropped winners. A row of a joint bid is flagged `joint_bid` and only
the first one carries the value. `report` prints counts: failures by reason and how many results
link to a landed contract notice by its number.

## KRS

```sh
export PUBLIC_SPEND_DATA_DIR=<data-directory>
uv run python -m public_spend.krs sample
uv run python -m public_spend.krs report
uv run python -m public_spend.krs refresh --from <YYYY-MM-DD> [--to <YYYY-MM-DD>]
uv run python -m public_spend.krs run [--min-free-gb 5]
uv run python -m public_spend.krs status
```

`sample` fetches 10,000 fixed random numbers of the register of entrepreneurs at one request per
second, about three hours; a rerun resumes it. It stops at the first HTTP 403 or 429. `report`
reads the sample files, and exits 1 when their field or personal-data scan fails. `refresh`
refetches the numbers listed in the daily bulletins.

`run` covers the whole range in about 15 days: first the numbers of all bulletins, then the other
numbers up to the highest one listed (at least 1,300,000), then a second pass over the numbers that
ended in error. It reuses the sample files, fetches new bulletins daily within the same request per
second, and resumes after any stop, also while reading the bulletins. A bulletin day that fails is
reported and passed over; after five in a row one extract is asked for, and the run stops only if
that fails too. Outcome counts per file are in `krs_run/manifest.jsonl` of the
data directory. `status` prints progress, the time left and the numbers in error. After a throttle
or an outage, `run` sends nothing for 6 hours or 15 minutes, however often it is restarted.

| Exit | Meaning of `run` | Restart |
|---|---|---|
| 0 | the range is done | no |
| 1 | unexpected failure | look first |
| 2 | wrong arguments or no data directory | no |
| 3 | throttled or blocked (HTTP 403 or 429) | after hours |
| 4 | source unavailable | after minutes |
| 5 | free space below the floor | after freeing space |
| 6 | another KRS run holds the lock | later |
| 143 | stopped by SIGTERM | when wanted |

## Marts

```sh
PUBLIC_SPEND_DATA_DIR=<data-directory> uv run python -m public_spend.marts
```

Builds every dbt model and runs its data tests in a work directory, then renames two files over the
old ones: `public_spend.duckdb`, internal, with every model, and `portal.duckdb`, the only file to
publish, with the tables below. A failed build, an unexpected column or a source that loses more
than 20% of its rows keeps the old files. The
column list is in `public_spend/marts/publish.py`. A full build reads all landing files again.

| Table | One row per |
|---|---|
| `company` | company of the register data, with its counts of linked awards and grants |
| `award` | notice, tender, lot and winner of TED and BZP; corrected notices are left out |
| `buyer` | buyer of an award |
| `grant` | project of the newest EU Funds lists |
| `monthly_summary` | month, source and currency |
| `source_status` | source: partition dates, missing days, published and dropped rows |

Rules for totals:

- Add up `summable_value` (`summable_eu_amount` for grants) only, and `summable_company_value` for
  a company, per currency. Nothing is
  converted. `value` is the amount as published; `value_status` says why it is not summed.
- `framework`: a framework agreement gives a ceiling, not spending, so it enters no total.
- Joint bids: one row carries the value, so a buyer or month counts it once; the other bidders are
  `joint_partner`. The notices do not give the shares, so no company total holds a joint bid: show
  those awards beside the total. `joint_bid` marks them.
- `out_of_range`: below zero, or an award above PLN 1 billion (250 million in any other currency),
  or a grant above PLN 10 billion (2.5 billion). Many awards above that are source errors, such as
  a lost decimal comma or a NIP typed as the value, but some are real. The row stays with its
  published amount and is counted in `monthly_summary` and `source_status`. Say next to a total
  that it leaves these out; wrong amounts below the limit remain.
- An award to a sole trader is never stored, so it is missing from the total of its buyer.
- `repeated`: a TED row with the procedure, winner, lot, value, currency and contract date of a row
  in a later notice, which keeps the value. Buyers list earlier contracts again in new notices.
- TED and BZP overlap: a BZP row with the buyer, winner, value, currency and contract date of a
  counted TED row is `also_in_ted`. A procedure described differently in the two is not found, so
  show totals per source, as `monthly_summary` does.
- Only NIP and REGON links are published. The `*_probable_krs` columns stay empty while
  `show_probable_links` in `transform/dbt_project.yml` is false. Turn it on only after the full
  KRS run: the portal then lists those links apart, labelled, outside every total.
- A buyer is its NIP; a REGON seen with one NIP only counts as that NIP; without a number it is
  its name. Units that publish under one NIP are one buyer.
- Months are those of publication for awards and of the project start for grants.

## Portal

```sh
PUBLIC_SPEND_DATA_DIR=<data-directory> uv run python -m public_spend.portal [--port 8000]
```

A read-only web app in Polish over `portal.duckdb`: overview, company search, company, buyer, and
data and method. No JavaScript, cookies or outside assets, and no access log. Set
`PUBLIC_SPEND_CONTACT_URL` to the address for error reports shown on the data page. A rebuild of
the marts is picked up without a restart; a file of an older version answers 503.

It listens on `127.0.0.1`. To publish it, put a reverse proxy in front for TLS, HSTS and rate
limits, and keep addresses and query strings out of the proxy log too.

## Link

```sh
PUBLIC_SPEND_DATA_DIR=<data-directory> uv run python -m public_spend.link
PUBLIC_SPEND_DATA_DIR=<data-directory> uv run python -m public_spend.link report
```

The first command does the [marts](#marts) build and prints match rates. `report` prints them
again. `party_link` gives every buyer, winner and beneficiary row one state:

- `confirmed`: the NIP or REGON is that of one company of the register.
- `probable`: no identifier matched, and the name with its legal form is that of exactly one
  company of the register. Only for parties from Poland.
- `ambiguous`: several companies fit, or the identifiers and the name disagree.
- `absent`: no company fits.

`confirmed_krs` and `probable_krs` are separate columns; never add them into one total. No source
lands a KRS number of a party, so the register number is the key of a link, not a way to it.

`probable` means little while the register data is a sample: a name that is unique there can belong
to many companies of the full register. Do not show these links before the full run.

## Docs

- [Data sources](docs/DATA_SOURCES.md): publishers, terms, limits and attribution.

## License

[MIT](LICENSE) for the code. The data keeps the terms of its sources.
