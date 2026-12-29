# Agent guide

## Commands

- Setup: see [Setup](#setup).
- Full check: `uv run python -m gates check`.

## Setup

Requires uv and Linux x64. This is the maintainer setup (local hooks enforce the repository owner
identity and a private denylist). External contributors see [CONTRIBUTING.md](CONTRIBUTING.md).

```sh
git config user.name RurociagDanych
git config user.email 98613664+RurociagDanych@users.noreply.github.com
uv run python -m gates setup --denylist <path-to-private-denylist>
```

Setup enables the versioned hooks and downloads the pinned, checksum-verified gitleaks.

## Test time budget

- Pre-commit under 5 s. Full check under 60 s for the whole project (under 30 s at this stage).
- Default tests: no network, no real sleeps, tiny artificial data, no browser, at most one shared
  dbt build per session.
- Few end-to-end tests. Anything over a few seconds is marked slow and runs only when its own code
  changes, and in CI.
- While working run focused tests; run the full check once on the final head and report its time.

## Gates

- Never bypass a hook or weaken a rule to get green.
- The private denylist lives outside the repository (`PUBLIC_SPEND_DENYLIST` or
  `git config gates.denylist`), one entry per line, matched as a whole token. Never commit it.
  A line `!portal.example.org` allows exactly that name although the entry `example.org` forbids its
  ending. Other names, entries and generic patterns still apply; an `!` line no entry covers fails.
  Without it every local gate fails; CI checks the generic patterns only.
- CI skips the owner identity, local gates do not: they refuse a history that holds a commit of
  another author or one merged in the GitHub interface.
- A new file type needs a reviewed addition to `gates/checks.py`. SQL is allowed in `transform/`
  only, PNG screenshots in `docs/` only and without metadata. Look at a screenshot before adding
  it: no gate reads its pixels.
- The e-mail allowlist in `gates/personal.py` changes only after review.

## Privacy

- Parsed source data reaches a writer only through `public_spend/privacy/`, as a `Record`.
- The one exception is `public_spend/originals.py`: with `PUBLIC_SPEND_ORIGINALS=keep` it stores the
  unparsed notices of BZP and TED, which name persons. Only the rebuild reads them. Never publish, log
  or quote them, load them with dbt or read them in the portal.
- Only data of natural persons is personal data: sole traders and civil partnerships included, legal
  entities and public bodies not. `judge` in `public_spend/privacy/party.py` sorts a party into
  everything, name only, or masked. Masking is irreversible: no hash, initials or number is kept.
- Unsure whether a name is a person's: mask. Unsure whether a party is a sole trader: name only.
- Change a rule together with a test, and measure on real rows what it masks. Print counts only.
  Bump `FILTER_VERSION` in `filter.py` and `filter_version` in `transform/dbt_project.yml`.
- Never log parsed values or response bodies. `lot_outcome` records are internal: publish sums only.
  Two marts are approved exceptions. `open_return`, a row per failed procedure not announced again
  yet: notice number, buyer and its voivodeship, CPV code, day, reason and end of the wait.
  `open_tender`, a row per tender whose deadline for offers has not passed: notice number, buyer id,
  name, town and voivodeship, CPV code, title, number of lots, estimate and currency, day of
  announcement, day and time of the deadline and the day it was last moved. A title is published
  only while its tender is open. Never a contractor, lot result or number of offers. Any other
  column or row per procedure needs a new owner approval.
- That title is the only free text that is stored. `title` in `public_spend/privacy/values.py` leaves
  it empty when it may name a person or holds an e-mail address, phone number or PESEL.
- Known limits: [remaining risk](docs/DATA_MODEL.md#remaining-risk).
- `first_names.py` and `rare_names.py` come from the PESEL register list, see
  [their source](docs/DATA_SOURCES.md#first-names).

## Fixtures

- Invented values only, never a trimmed real response.
- Persons are named like `Anna Testowa`: the filter must know the first name. `Osoba Testowa` where
  it must not.
- NIP starts with `000`; KRS numbers are `0009000000` or above.
- REGON starts with `99`, outside the regional prefixes `01`-`97`. `00` is not safe: it holds
  old real numbers.
- E-mail uses `example.com` or a `.test` domain; phone numbers start with `000`.
- Build values that a gate must reject at runtime in the test, not as literals.

## Conventions

- One module per responsibility, no catch-all modules; for example `gates/forbidden.py` holds
  forbidden strings and `gates/personal.py` personal data.
- dbt models and macros live in `transform/`, staging apart from the link; `public_spend/link/`
  only runs them and reports.
- Split a source file before it exceeds about 600 lines.
- Public modules, classes and functions have short docstrings. Comments explain why.
- Conventional Commits, subject at most 72 characters, no AI or co-author trailers.
