# Security Policy

## Scope

Security and privacy reports are welcome for:

- **Privacy filter bypasses:** natural-person names, PESEL numbers, or sole-trader identifiers
  reaching landing files or the published database.
- **Portal security and logging:** XSS, SQL injection, path traversal, header bypasses, or
  accidental logging of client IP addresses or search queries.
- **Parser and collector robustness:** denial of service, unbounded memory growth, or path
  traversal when reading upstream APIs or archives.

## Reporting a vulnerability

Report vulnerabilities privately through GitHub's private vulnerability reporting feature under the
repository's **Security** tab.

**Do not post real personal data or raw upstream API responses** in public issues, pull requests or
reports. Reproduce findings using invented values following the fixture rules in
[AGENTS.md](AGENTS.md#fixtures) (for example `Anna Testowa`, NIP starting with `000`, REGON
starting with `99`, domains `example.com` or `.test`).

## Known out-of-scope limits

- Official upstream notices linked from award pages are published by TED and BZP and are outside
  this repository's control ([remaining risk](docs/DATA_MODEL.md#remaining-risk)).
- The portal is designed to run behind a reverse proxy; TLS termination and external rate limiting
  are expected at the proxy layer.

## Privacy fix process

When a privacy filter rule changes what is masked or dropped, the fix bumps `FILTER_VERSION` in
`public_spend/privacy/filter.py` (and `filter_version` in `transform/dbt_project.yml`). Existing
landing files written under earlier versions are then flagged in `quality.older_filter_files` so
operators know which partitions require refetching.
