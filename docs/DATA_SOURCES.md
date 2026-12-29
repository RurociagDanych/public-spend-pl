# Data sources

> Purpose: record the publisher, terms and limits of every source before anything is collected.
> Audience: contributors, reviewers and users of the published data.
> Last reviewed: 2026-12-29

- [Status of the outputs](#status-of-the-outputs)
- [Attribution](#attribution)
- [KRS API](#krs-api)
- [EU Funds project list 2014-2020](#eu-funds-project-list-2014-2020)
- [EU Funds project list 2021-2027](#eu-funds-project-list-2021-2027)
- [BZP](#bzp)
- [TED](#ted)
- [First names](#first-names)
- [CPV names](#cpv-names)

The code is under the [MIT licence](../LICENSE). That licence does not cover the data: each source
below keeps its own terms. Quotes keep the language of the page they come from.

## Status of the outputs

The outputs of this project are processed data. They are filtered, reduced to selected fields and
combined, and may be late or incomplete. They are not an official register and have no legal effect.
Check the official source before relying on a record.

## Attribution

The data page of the portal says the same in Polish, without KRS and EU Funds while contractors are
hidden:

```text
Sources: National Court Register (KRS) API, Ministry of Justice; lists of EU Funds projects,
Ministry of Funds and Regional Policy; Biuletyn Zamowien Publicznych, Public Procurement Office;
TED, (c) European Union. The data has been processed by Przetargownik and is not an official
register. None of these publishers endorses this project.
```

The time each source was retrieved is shown with the data.

## KRS API

- Publisher: Ministry of Justice.
- Primary link: [KRS open API](https://prs.ms.gov.pl/krs/openApi).
- Terms: [dataset on the data portal](https://dane.gov.pl/pl/dataset/27606,api-krajowego-rejestru-sadowego-api-krs),
  licence `CC0 1.0` in its [metadata](https://api.dane.gov.pl/1.4/datasets/27606).
- Legal basis named on the API page: art. 4b ust. 2 of the KRS act, with art. 24 ust. 1 of the
  open data act of 2021.
- Required wording: none found.
- Limits: the dataset description says "API nie wymaga tokenu i nie posiada limitów pobrań".
  Whether the service throttles in practice is unknown.
- Personal data: register extracts also describe persons. CC0 does not remove data protection
  duties.
- Date checked: 2026-12-22.

## EU Funds project list 2014-2020

- Publisher: Ministry of Funds and Regional Policy.
- Primary link: [list page](https://www.funduszeunijne.gov.pl/strony/o-funduszach/projekty/lista-projektow/lista-projektow-realizowanych-z-funduszy-europejskich-w-polsce-w-latach-2014-2020/).
- Terms: [dataset on the data portal](https://dane.gov.pl/pl/dataset/1176,lista-beneficjentow-projektow-funduszy-europejskich-2014-2020),
  licence `CC0 1.0` (described as "Other (Public Domain)") in its
  [metadata](https://api.dane.gov.pl/1.4/datasets/1176).
- Required wording: none found.
- Limits: XLSX files, update frequency "Kwartalnie" (quarterly). No download limit found.
- Personal data: the list names beneficiaries, who can be natural persons; those are masked.
- Date checked: 2026-12-22.

## EU Funds project list 2021-2027

- Publisher: Ministry of Funds and Regional Policy.
- Primary link: [list page](https://funduszeeuropejskie.gov.pl/raporty-i-analizy/lista-projektow-realizowanych-z-funduszy-europejskich-w-polsce-w-latach-2021-2027/).
- Terms: [dataset on the data portal](https://dane.gov.pl/pl/dataset/13939,lista-beneficjentow-projektow-funduszy-europejskich-2021-2027),
  licence `CC0 1.0` in its [metadata](https://api.dane.gov.pl/1.4/datasets/13939).
- Required wording: none found.
- Limits: XLSX files, update frequency "Kwartalnie" (quarterly). No download limit found.
- Personal data: the list names beneficiaries, who can be natural persons; those are masked.
- Date checked: 2026-12-22.

## BZP

Biuletyn Zamowien Publicznych, read through the e-Zamowienia API.

- Publisher: Public Procurement Office (Urzad Zamowien Publicznych, UZP).
- Primary link: [integration page](https://ezamowienia.gov.pl/pl/integracja/).
- Documents: [API manual](https://media.ezamowienia.gov.pl/pod/2022/08/Zala%CC%A8cznik-3-Instrukcja-integracji-z-API-BZP.zip),
  [API rules](https://media.ezamowienia.gov.pl/pod/2023/01/Regulamin-korzystania-z-API.pdf),
  [platform terms](https://ezamowienia.gov.pl/pl/regulamin/),
  [announced changes](https://ezamowienia.gov.pl/pl/planowane-zmiany-w-api-bzp/).
- Terms, access: the integration page calls the service "bezpłatna, publicznie dostępna i nie
  wymaga uzyskania dodatkowych licencji". Section 11 of the platform terms says the use of the
  service is free of charge.
- Terms, reuse: **unclear**. Section 11, the API manual and the API rules state no conditions for
  reuse and do not say that there are none. The data portal has a
  [UZP dataset](https://api.dane.gov.pl/1.4/datasets/916) for the bulletin marked `CC0 1.0`, but it
  is a link entry and does not name the API.
- Legal context:
  [open data act, consolidated text of 2023](https://api.sejm.gov.pl/eli/acts/DU/2023/1524/text.html).
  Art. 5 gives a right to reuse information shared in a public body's system. Art. 11 ust. 4
  requires a body that shares it outside the data portal and the public information bulletin to
  state the conditions or their absence. Art. 39 ust. 1 pkt 2 provides for a reuse request when
  neither was stated. Whether a request is needed here is an open question for the publisher.
- Required wording: none found.
- Limits: a guaranteed 30 requests per minute per IP address, above it HTTP 403. The publisher asks
  clients to send a `User-Agent`. From 2027-01-11 a page holds at most 100 notices and wrong
  parameters are rejected. Result notices are public for 4 years (platform terms, section 6); on 2026-12-23 the API
  still served those of March 2021.
- Conflict: the API rules say the services named in them cannot be used anonymously, while the
  integration page says access to the BZP API is anonymous.
- Personal data: the platform terms say that contact data in notices can include personal data.
- Date checked: 2026-12-22.

### Moved deadlines

- `submittingOffersDate` of a contract notice is the deadline for offers in UTC. The service changes
  it silently when the deadline moves, while the body of the notice keeps the first one. A landed
  deadline is right on the day of the fetch and grows old after it.
- A move is also published as a notice of type `NoticeUpdateNotice`; there are 240 to 340 a day for
  changes of every kind. Field 3.1 names the kind of the changed notice, 3.2 its number without a
  version, and each 3.4.1 one change as text. A moved deadline names field 8.1 with the old and the
  new time in Warsaw. Of 719 changes of contract notices in three days, 653 had one (measured
  2026-12-29). A deadline can move more than once, and to an earlier time.
- These notices are read for days from 2026-12-01 on (`CHANGES_FROM` in `public_spend/bzp/collect.py`):
  the contract notices of all days before were fetched again on 2026-12-29. Only the number of the
  changed notice, the time of publication and the new deadline are landed. A day is complete only
  when their list agrees with the statistics too.
- `change_notices` counts them per day, `unread_deadline_change` those that move a deadline, or may do
  so, in a form that cannot be read. Neither is part of `listed_notices`, which the month check
  compares with the statistics.

### Known source faults

- Result notices without a result: some published notices have an empty section V, no sections on
  offers, winner or contract, no named contractor and an empty `procedureResult` (seen on
  2021-11-28, 2021-11-29 and 2022-07-19). They give no lot and no award and are counted per day as
  `result_no_outcome`. Every other result without a readable outcome counts as unreadable.
- Wrong statistics for 2024-02-14: `notice/stats` counts 702 result and 887 contract notices, the
  list holds 370 and 460. Seen on 2026-12-24: every notice type is counted about twice there, 3135
  notices in all, while the day's notice numbers span 1702 and the list holds 1631 of them. The day
  is accepted only with exactly these four numbers; the 759 counted too many are stored with the
  day as `source_count_excess` and taken off the statistics in the month check. The exception is
  `KNOWN_COUNT_ERRORS` in `public_spend/bzp/collect.py`; add a day only with such evidence.
- Lost decimal comma: many result notices published from 2022-10-13 to about 2022-12-08 state the
  contract value (field 8.2, section VIII) 100 times too high, as in "809853777 PLN", while the
  price of the chosen offer (field 6.4, section VI) of the same lot is right: "8098537,77 PLN".
  Correct notices stand on the same days, and 6.4 is often a unit price, so neither the date nor a
  difference alone proves the fault. The parser reads both; the
  [repair rule](DATA_MODEL.md#rules-for-totals) is `value_repaired`. A value 90 to 110 times that
  price, but not exactly 100 times, may have the same fault or be right. It is not repaired but left
  out of the totals as `unconfirmed`.
- No currency in early 2021: result notices published until 2021-06-11 mostly give the amount
  without a currency; from March to May 2021 about 120 awards state PLN. All 8,957 original notices
  with an amount and no currency from 2021-01-01 to that day were read: 7,203 state their estimate
  in PLN only, 1,740 state none and 14 name another currency. PLN is assumed (`currency_assumed`)
  except for those 14 and for one whose amount is 1,960 times its own estimate.
  For the 1,740 nothing in the notice supports the assumption.

## TED

Tenders Electronic Daily, the supplement to the Official Journal of the European Union.

- Publisher: Publications Office of the European Union.
- Primary link: [legal notice](https://ted.europa.eu/en/legal-notice).
- API: [search API documentation](https://docs.ted.europa.eu/api/latest/search.html).
- Terms for notices: "Unless otherwise noted, the procurement notices published in the Supplement to
  the Official Journal of the European Union can be freely reused, for commercial or non-commercial
  purposes."
- Excluded: logos, including the TED logo, need prior consent. Names, trademarks and other
  industrial property are not licensed. Third-party works and content depicting identifiable
  private individuals can need further permission.
- Required wording: none stated for notices. The editorial content of the sites is CC BY 4.0 and is
  not used here.
- Downloads used: the Search API lists the result notices of a day, and the
  [daily XML package](https://ted.europa.eu/en/simap/developers-corner-for-reusers) of the OJ S
  issue holds their eForms XML.
- Limits: the fair usage policy on that page allows 600 notice views or downloads from one IP in
  less than 6 minutes and 700 HTTP requests a minute. This project sends at most one a second.
- Known fault: some notices published from 2026-02-24 to 2026-04-30 state amounts too high, even 100
  or 1000 times, and the notice mostly does not tell which. Whole amounts in
  PLN of at least 100,000,000 from these weeks are left out of the totals as
  [`unconfirmed`](DATA_MODEL.md#rules-for-totals); smaller wrong ones stay in.
- Date checked: 2026-12-22.

## First names

Used by the privacy filter to recognise a person's name; not published by the portal.

- Publisher: Ministry of Digital Affairs (Ministerstwo Cyfryzacji).
- Primary link: [Lista imion występujących w rejestrze PESEL](https://dane.gov.pl/pl/dataset/1667),
  the two files of first names ("imię pierwsze") as of 2026-01-20.
- Terms: licence [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) in its
  [metadata](https://api.dane.gov.pl/1.4/datasets/1667).
- Required wording: none found for the underlying PESEL dataset; attributed here, in `LICENSE`,
  and in `public_spend/privacy/first_names.py` and `public_spend/privacy/rare_names.py`.
- What is kept: nearly all names with at least 50 bearers, without Polish diacritics and counts, minus
  words common in trade names. The list holds no surnames and nothing about single persons.
- Rarer first names: `public_spend/privacy/rare_names.py` is derived from data prepared by
  [RejestrImion.pl](https://rejestrimion.pl/dane-do-pobrania), licensed under
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), based on the Ministry of Digital
  Affairs PESEL dataset ([dane.gov.pl/pl/dataset/1667](https://dane.gov.pl/pl/dataset/1667),
  [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)) as of 2026-01-20 (taken on
  2026-12-24 because dane.gov.pl did not answer; covers names with two or more bearers).
  Modifications: extracted 56,065 one-word names longer than two letters not in `first_names.py`,
  folded case and diacritics, filtered trade words, removed bearer counts, and packed the sorted
  list with prefix-delta encoding, zlib and base85. They count only beside a word with the ending
  of a surname. RejestrImion.pl does not endorse this project or its use of the data.
- Update: yearly at the source; a new list is not fetched automatically.
- Date checked: 2026-12-23.

## CPV names

Used by the portal to name what a procedure buys.

- Publisher: Publications Office of the European Union.
- Primary link: [eForms SDK](https://github.com/OP-TED/eForms-SDK), version 1.16.1, file
  `translations/code_pl.xml`.
- Terms: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- Attribution: on the data page of the portal, here, in `LICENSE` and in
  `public_spend/portal/cpv.py`.
- Modifications: extracted only the 9,454 Polish CPV names, sorted and packed with zlib and base85.
  The Publications Office does not endorse this project or its use of the data.
- Update: a new version is not fetched automatically.
- Date checked: 2026-12-27.
