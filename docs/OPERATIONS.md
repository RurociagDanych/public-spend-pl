# Operations

> Purpose: run, schedule and repair the pipeline and the portal.
> Audience: operators and reviewers.
> Last reviewed: 2026-12-28

- [Daily run](#daily-run)
- [Backfill](#backfill)
- [Alerts](#alerts)
- [Quality report](#quality-report)
- [Containers](#containers)
- [Fetch](#fetch)
- [Original notices](#original-notices)
- [EU Funds](#eu-funds)
- [TED](#ted)
- [BZP](#bzp)
- [KRS](#krs)
- [Portal](#portal)

## Daily run

```sh
PUBLIC_SPEND_DATA_DIR=<data-directory> uv run python -m public_spend.pipeline daily
```

Refreshes the KRS numbers of the new bulletins, lands the missing TED and BZP days (and the last
seven BZP days again), lands a changed EU Funds list, then builds, tests and publishes the
[marts](DATA_MODEL.md). The first run on an empty directory fetches twelve months, which takes hours.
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
numbers the publisher listed), `parsed`, `kept`, `masked`, `dropped` by reason and `errors`.
`pipeline/manifest/<source>/` holds the same counts per landing file. `source` equals
`parsed + errors`; in EU Funds and KRS each parsed row is `kept`, `masked` or `dropped`, while a TED or BZP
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
with the collectors, filter, files and checks of the daily run. BZP takes most of
the time, because of its request limit: January 2021 to April 2026 took about 14 hours, and the
landing files of 2021 to 2026-12-22 take 200 MB (measured 2026-12-24). Stop it at any
time: the same command goes on where
it stopped, and asks again for every day that is missing. `gaps` lists those days with the reason
and sends no request; both exit 1 while there is one. `--replace` fetches published days again, from the start of the range each time.

Days are fetched into `backfill/` of the data directory and published one month at a time, when the
month passes: the days list as many notices as the source counts for them, at most 5% of the awards
lack a date, buyer, winner, number or CPV, the awards per notice do not collapse, and the share of masked or dropped rows and the share without a value stay
near those of the last month published before. A held month is reported and leaves the published files as they
are. Look at `pipeline/backfill/<source>/<month>.json`; then run again with `--replace` for a wrong
count, or with `--accept <YYYY-MM>` when the change is in the source. A run over part of a month
checks and records the whole month, so the count is compared only when all its days are there.

It may run beside the daily run, which it waits for, but not beside another command or data
directory that asks TED or BZP: they would not share the request rate. The next daily run, or
`python -m public_spend.marts`, puts the new days in the portal. On 2 cores and 2.07 million awards
that build took 13 minutes with a peak resident size of 1.8 GB (2026-12-24, `/usr/bin/time -v`); it
ran under a 3 GB cgroup limit, which the file cache filled without the build being killed.

In a container: `docker compose run -d -T job python -m public_spend.pipeline backfill`.

## Alerts

```sh
export PUBLIC_SPEND_ALERT_URL=<webhook>          # or:
export PUBLIC_SPEND_ALERT_COMMAND="<command>"
```

After `daily` and `backfill` one short notice names the problems that are open:

- a source failed or was paused in the newest daily run, the build failed, or a run crashed;
- a backfill of a source left days out, or a month is held. A later run over part of that range
  keeps the notice until no day of it is left out;
- a source has been `deferred` in every daily run for 3 days. During a long `krs run` this is
  expected for KRS;
- the published data of a source is older than the portal accepts, or absent;
- the amounts of TED or BZP [look wrong](#amounts-that-look-wrong);
- `BZP has 7 unread deadline changes`: in the landing files of the last 7 days
  [`unread_deadline_change`](DATA_SOURCES.md#moved-deadlines) is above 5, or above 5% of
  `change_notices`, so the portal may show old deadlines. Files without the counters add nothing;
- one of those landing files cannot be read.

The URL gets a POST with JSON `{"text": "..."}`; redirects are not followed. The command is run
without a shell, gets the text on standard input, and its output is discarded. If both are set,
only the URL is used; with neither, nothing is sent. A notice holds source names, dates, counts
and fixed words, never a path, host or parsed value.

A problem is sent when it appears, then again every 7 days while it lasts, and as new if it returns
after it was gone (`pipeline/alerts.json`). One notice names up to 10; the rest follow after the next
run. A notice that fails is logged as `alert: not sent`,
tried again after the next run, and never changes the exit status. A run that is killed, or that
never starts, sends nothing: watch the scheduler for that.

### Amounts that look wrong

`TED amounts look wrong since 2026-02-25: many large ones without grosze` means that the source may
publish amounts far too high. Only days with at least 100 published awards in PLN above zero count,
without `repeated` ones and with repaired amounts as published here. A day alarms when it and the 4
such days before it hold at least 10 notices with a whole amount of at least 100 million PLN (TED) or
20 million PLN (BZP), and at least 3 times what the 60 such days before them lead to expect; the first
30 days of a source never alarm. The problem is open until the last alarm day lies more than 14 days
before the newest publication day of the source.

On an alarm read the original notices of these days, compare the amounts within each notice, then
decide on a rule. Nothing is held or repaired automatically.

Backtest on 2021 to 2026, with the BZP amounts as stated before their repair: BZP alarms on 2022-10-13,
the first day of its fault, TED on 2026-02-25, the second day, and there is no other alarm in six
years. Its limits:

- the thresholds were chosen on these same two faults, so a new one may be found later or not at all;
- faults that make amounts smaller, or touch only small ones, stay unseen;
- an alarm can fall silent while a long fault goes on, because its weeks enter the comparison.

## Quality report

```sh
PUBLIC_SPEND_DATA_DIR=<data-directory> uv run python -m public_spend.pipeline quality [--source ted]
```

Prints the open problems (the list of the alerts) and the `quality` table of the published file, per
source and month; the portal shows the same table at `/jakosc`. The table is rebuilt with the marts,
so a held month appears there after the next build. It exits 1 when nothing is published.

A month is the publication day (TED, BZP), the data date of a list (EU Funds) or the bulletin or
retrieval day (KRS). Months without a file have a row too. TED and BZP share one range of days, and
`missing_days` counts the days of it without a file. The counts are the sums of
`pipeline/manifest/`; as in a run manifest, a file without a source count is only counted as
`uncounted`. `older_filter` counts the files written under an earlier `FILTER_VERSION` or before the version was
kept; the `filter_version` in `pipeline/manifest/<source>/` tells which. A file that another run lands during a build is counted by the next one. Shares of empty fields and of links are over the published awards and grants of the
files of the month.

## Containers

```sh
docker compose up -d --build
```

`web` serves the portal on `127.0.0.1:8000` (`PORTAL_PORT` changes it) and `job` does one daily run;
both use one image, run as a non-root user and share the `data` volume. `job` takes the
[alert](#alerts) variables and `PUBLIC_SPEND_ORIGINALS` from the environment. The portal answers 503 until
the first run has published. Schedule later runs with cron, after 02:00 UTC, when the day before is
over in UTC and in Poland:

```cron
30 3 * * * cd <checkout> && docker compose run --rm -T job
```

## Fetch

```sh
PUBLIC_SPEND_DATA_DIR=<data-directory> uv run python -m public_spend <krs|eu_funds|bzp|ted>
```

A changed [privacy rule](DATA_MODEL.md#privacy-rules) reaches landed rows only through `--replace`, or
through a [rebuild](#original-notices) of days whose originals are kept: the landing files do not hold
what the filter left out.

Filtered rows land in compressed files, one per source and day, number range or list file. A rerun skips
finished partitions; `--replace` fetches them again. A new file passes the checks of the
[daily run](#daily-run). By default no response body is written to disk.

## Original notices

```sh
export PUBLIC_SPEND_ORIGINALS=keep
uv run python -m public_spend.pipeline rebuild --source bzp --from 2026-01-01 --to 2026-01-31
```

With `PUBLIC_SPEND_ORIGINALS=keep` the daily run, the backfill and the single source commands also store
the notices of every BZP and TED day they fetch, in `originals/<source>/<day>.jsonl.gz` of the data
directory. Any other value, or none, stores nothing. A line is one notice: for BZP its type, the number
of that type in the statistics and the notice object; for TED the publication number and the XML
(`xml_base64` when it is not UTF-8). KRS and EU Funds are not kept.

**These files name persons and hold contact data, unmasked.** Only their owner can read them (files
0600, directories 0700). Never publish, share or commit them, and mind backups of the data directory. In
containers `web` mounts the same volume; the portal does not read them.

A day is stored whole, before it is parsed, so a parser error does not lose it. A refetch replaces it;
an incomplete one leaves the older file. With less than 5 GB free, or when the write fails, the day is
landed without its originals and one line says so; an older file then stays. Gzipped, a BZP result takes
about 2 KB, a BZP contract notice 6.5 KB and a TED notice 5 KB.

`rebuild` writes the landing files of a range again from the originals, for example after a new field or
a changed filter. It sends no request and uses the parser, filter and checks of a fetched day. `--to` is
yesterday by default. Days without originals are listed and left alone, and so are days that wait in a
[backfill](#backfill) for the check of their month. It exits 1 when a day failed, and 6 when another
command holds the source. A day refetched later without keeping it goes back to its older originals.
Run `python -m public_spend.marts` afterwards.

To delete the originals, all or of one day, while no run is active:

```sh
rm -r "$PUBLIC_SPEND_DATA_DIR/originals"
rm "$PUBLIC_SPEND_DATA_DIR/originals/bzp/2026-01-05.jsonl.gz"
```

Landing files and the portal stay as they are. Unset the variable too, or the next run stores new ones.

## EU Funds

```sh
PUBLIC_SPEND_DATA_DIR=<data-directory> uv run python -m public_spend eu_funds
```

Lands the newest project list of 2014-2020 and of 2021-2027, one file each, named after the dataset,
its data date and the file number; an unchanged list is not downloaded again. Each file is a full
list: load only the newest one of a dataset. A `project` row holds `value` and `eu_amount` in
`currency`, and the voivodeships where the project is carried out. The `rows` counter equals the
project rows, masked ones included, plus the `drops` counts plus the `rows_unreadable` counter (rows naming no
beneficiary). The lists give no NIP, so no beneficiary has numbers. A
local government listed with its unit (`Gmina X / its school`) is stored as the local government
only. The source file is held in memory only.

## TED

```sh
PUBLIC_SPEND_DATA_DIR=<data-directory> uv run python -m public_spend ted
```

Lands the award notices of Polish buyers of the last 365 finished days, one file per publication
day, with one row per winner and lot. Notices since late 2022 can be eForms XML; older ones use the
`TED_EXPORT` forms F03, F06, F21, F22, F25, T02 and 18 (defence). F13, a design contest, awards no
contract. A utility's F06 award that states only the conclusion date, with no contractor, gives no
row and counts as a `malformed` drop. A day with a notice of any other kind is not written. Older
forms rarely state the NIP of a party, so fewer of their rows are linked by an identifier. A rerun resumes
and adds the days that are new. A row of a joint tender carries the value only once: join its parties by `publication_number` and
`tender_id`. A row whose `changes_notice` is set corrects an earlier notice, which stays stored.
Each winner of a `framework` agreement can carry the same ceiling, so the [marts](DATA_MODEL.md) never add
framework values up, and they leave out corrected notices.

## BZP

```sh
export PUBLIC_SPEND_DATA_DIR=<data-directory>
uv run python -m public_spend bzp
uv run python -m public_spend bzp --last 7 --replace
uv run python -m public_spend.bzp report
```

The first command lands the contract and result notices of the last 365 finished days, one file per
publication day in UTC, at 24 requests a minute. A rerun resumes it. A day whose
list differs from the statistics of the publisher, or holds a notice of another day, is not written;
the run goes on and exits 1, and the next run asks for that day again. The second command refetches the last seven days manually; the daily run already does this.
A contract notice holds the deadline of the day of the fetch. From 2026-12-01 on the first command also
lands [later moves](DATA_SOURCES.md#moved-deadlines) of a deadline as `deadline_change` rows. A day from
then on that an older version landed holds no moves and no `change_notices` counter, and no check
reports it. Neither a rerun nor a rebuild from its older originals adds them: refetch such days once
with `--last <days> --replace`.

Result notices give one `award` row per lot and winner and one internal `lot_outcome` row per lot,
also for cancelled lots. A row of a joint bid is flagged `joint_bid` and only
the first one carries the value. `report` prints counts: failures by reason and how many results
link to a landed contract notice by its number, overall and by year of the result.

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
second; a rerun resumes it. It stops at the first HTTP 403 or 429. `report`
reads the sample files, and exits 1 when their field or personal-data scan fails. `refresh`
refetches the numbers listed in the daily bulletins.

`run` covers the whole range at one request per second, which takes days: first the numbers of all bulletins, then the other
numbers up to the highest one listed (at least 1,300,000), then a second pass over the numbers that
ended in error. It reuses the sample files, fetches new bulletins daily within the same request per
second, and resumes after any stop, also while reading the bulletins. A bulletin day that fails is
reported and passed over; after five in a row one extract is asked for, and the run stops only if
that fails too. Outcome counts per file are in `krs_run/manifest.jsonl` of the
data directory. `status` prints progress, the time left and the numbers in error. After a throttle
or an outage, `run` sends nothing for 6 hours or 15 minutes, however often it is restarted.
When the privacy filter itself fails on a record, `sample` and `run` stop with exit 1 and name the count; the
file is not written, so a restart after the fix asks for its numbers again.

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

## Portal

```sh
PUBLIC_SPEND_DATA_DIR=<data-directory> uv run python -m public_spend.portal [--port 8000]
```

A read-only web app in Polish, named "Przetargownik", over `portal.duckdb`: overview, newest
notices, buyer search, buyer, amounts that wait for a confirmation (`/weryfikacja`), data and method,
and [data quality](#quality-report) with the sums beside the reports of UZP. No JavaScript, cookies
or outside assets, and no access log.

`/najnowsze` lists the open tenders, the newest awards and the failed tenders that may come back, of
all buyers and never with a contractor. Every filter is in the address, so a view can be saved:

- `widok=otwarte|udzielone|wroci`. Without it the open tenders are shown, but an address with `dni` or
  `od` leads to the awards, which were the default before;
- open tenders: `czas=7|14`, the least days left, and `sort=termin` for the nearest deadline first;
- awards: `dni=3|7|30` and `od=100000|1000000|10000000` (PLN). The days count back from the newest
  award in the data, so an old file still shows entries;
- failed tenders: `powod=no_offers|over_budget`;
- all views: `b=<CPV division>` and `w=<voivodeship>`, which can repeat, and `q=<words>`. It keeps the
  entries whose buyer name, buyer town, CPV names or, for open tenders, title hold every word, or a
  word with another short ending.

Any other value means the default. A tender is left out once its deadline has passed in Warsaw time,
which is checked on every request; a proxy that keeps pages delays that by as long as it keeps them.

| Variable | Effect |
|---|---|
| `PUBLIC_SPEND_CONTRACTORS` | `show` adds company search, company pages, contractor names, KRS and EU Funds. Any other value, or none, hides them, and `/firmy` answers 404 |
| `PUBLIC_SPEND_CONTACT_URL` | an `https:` or `mailto:` address on the data page, for errors and requests to remove data. Any other value stops the start with exit 2 |

Contractors are hidden by default because the name of a person can pass the
[privacy filter](DATA_MODEL.md#remaining-risk), and the company register is only partly loaded. The
switch changes the pages only: `portal.duckdb` still holds the contractors. A rebuild of the marts is picked up without a restart; a file of an older version
answers 503.

It listens on `127.0.0.1`. To publish it, put a reverse proxy in front for TLS, HSTS and rate
limits, and keep addresses and query strings out of the proxy log too.
