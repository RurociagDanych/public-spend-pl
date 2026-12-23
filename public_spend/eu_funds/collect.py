"""Find the newest list file of each EU Funds dataset and filter its rows.

A file can name natural persons, so it is held in memory and never written to disk.
"""

from __future__ import annotations

import json
from collections.abc import Container, Iterator
from dataclasses import dataclass
from datetime import date
from urllib.parse import urlsplit

from public_spend import privacy
from public_spend.eu_funds.parse import ListError, parse_list
from public_spend.fetch import Client
from public_spend.landing import Partition
from public_spend.privacy import Drop, Record, Source

API_URL = "https://api.dane.gov.pl/1.4/datasets"
# The lists of 2014-2020 and 2021-2027.
DATASETS = (1176, 13939)


@dataclass(frozen=True)
class Resource:
    """One downloadable file of a dataset."""

    number: int
    data_date: date
    url: str
    file_format: str


def newest_resource(client: Client, dataset_id: int) -> Resource:
    """The CSV or XLSX file with the latest data date; the portal's CSV copy is preferred."""
    query = {"page": 1, "per_page": 100, "sort": "-data_date"}
    listing = json.loads(client.get(f"{API_URL}/{dataset_id}/resources", query))
    found = []
    for entry in listing["data"]:
        attributes = entry["attributes"]
        url, file_format = attributes.get("csv_file_url"), "csv"
        if not url:
            url, file_format = attributes.get("file_url"), str(attributes.get("format")).lower()
        if url and file_format in ("csv", "xlsx"):
            day = date.fromisoformat(attributes["data_date"][:10])
            found.append(Resource(int(entry["id"]), day, url, file_format))
    if not found:
        raise ListError("the dataset lists no usable file")
    newest = max(found, key=lambda resource: (resource.data_date, resource.number))
    parts = urlsplit(newest.url)
    if parts.scheme != "https" or not (parts.hostname or "").endswith(".gov.pl"):
        raise ListError("the file is not on a gov.pl host")
    return newest


def newest_files(client: Client | None = None) -> list[Partition]:
    """One partition per dataset, named after its newest file, so an unchanged file is skipped."""
    client = client or Client(Source.EU_FUNDS)
    newest = {dataset: newest_resource(client, dataset) for dataset in DATASETS}
    return [
        Partition.of_resource(dataset, resource.number, resource.data_date)
        for dataset, resource in newest.items()
    ]


def collect(
    client: Client, partition: Partition, known_ids: Container[str] = frozenset()
) -> Iterator[Record | Drop]:
    """The filtered projects of one file, then how many rows it had and how many were unreadable."""
    resource = newest_resource(client, int(partition.name.split("-")[0]))
    if not partition.name.endswith(f"-{resource.number}"):
        raise ListError("the newest file changed during the run")
    rows = unreadable = 0
    for parsed in parse_list(client.get(resource.url), resource.file_format):
        rows += 1
        if parsed is None:
            unreadable += 1
        else:
            yield privacy.eu_funds_project(parsed, known_ids)
    for name, count in (("rows", rows), ("rows_unreadable", unreadable)):
        yield privacy.eu_funds_counter({"counter": name, "count": count})
