"""Output types of the filter and the field allowlist of every record kind."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from types import MappingProxyType


class Source(StrEnum):
    """A data source."""

    KRS = "krs"
    EU_FUNDS = "eu_funds"
    BZP = "bzp"
    TED = "ted"


class Reason(StrEnum):
    """Why a record was dropped. A closed set, so a reason can never carry a value."""

    MALFORMED = "malformed"
    FILTER_ERROR = "filter_error"
    PESEL = "pesel"
    MIXED = "mixed_or_consortium"
    NO_LEGAL_FORM = "no_legal_form"


# Stands for the name of a person in every source and record; no other field of the party is stored.
MASKED = "[masked]"

PARTY_FIELDS = ("name", "nip", "regon", "country", "locality", "voivodeship")


def _party(role: str) -> tuple[str, ...]:
    return tuple(f"{role}_{field}" for field in PARTY_FIELDS)


_AWARD = ("lot_number", "cpv", "value", "currency", "published_on")

ALLOWED: Mapping[tuple[Source, str], frozenset[str]] = MappingProxyType(
    {
        key: frozenset(fields)
        for key, fields in {
            (Source.KRS, "company"): (
                *("krs", "nip", "regon", "name", "legal_form", "registered_on"),
                *("locality", "voivodeship", "pkd_main", "status", "last_entry_on"),
            ),
            (Source.KRS, "lookup"): ("krs", "outcome"),
            (Source.KRS, "batch"): ("retrieved_on", "requests", "seconds", "numbers"),
            (Source.EU_FUNDS, "project"): (
                *("contract_number", "programme", "fund", "value", "eu_amount", "currency"),
                *("started_on", "ended_on", "voivodeships"),
                *_party("beneficiary"),
            ),
            (Source.EU_FUNDS, "counter"): ("counter", "count"),
            (Source.BZP, "contract_notice"): (
                *("notice_number", "notice_type", "published_on", "cpv", "cpv_additional"),
                *("order_type", "procedure_type", "buyer_type", "lot_count", "lots"),
                *("offer_deadline", "deposit_required", "performance_bond_required"),
                *("variants_allowed", "framework", "value", "currency"),
                *("title", "offer_deadline_at"),
                *_party("buyer"),
            ),
            (Source.BZP, "deadline_change"): (
                *("changed_notice_number", "published_at", "offer_deadline_at"),
            ),
            (Source.BZP, "award"): (
                *("notice_number", "contract_notice_number", "concluded_on", "joint_bid"),
                *("framework", "offer_price", "offer_currency", *_AWARD),
                *_party("buyer"),
                *_party("winner"),
            ),
            (Source.BZP, "lot_outcome"): (
                *("contract_notice_number", "lot_number", "cpv", "outcome"),
                *("cancellation_basis", "offers", "published_on"),
            ),
            (Source.BZP, "counter"): ("counter", "count"),
            (Source.TED, "counter"): ("counter", "count"),
            (Source.TED, "award"): (
                *("publication_number", "notice_id", "changes_notice", "procedure_id", *_AWARD),
                *("tender_id", "tenderers", "framework", "awarded_on", "concluded_on"),
                *_party("buyer"),
                *_party("winner"),
                # The total that the notice states itself, the same on each of its rows.
                *("notice_value", "notice_currency"),
            ),
        }.items()
    }
)

_SEAL = object()


class Record:
    """An allowlisted record. Only the filter builds one, and writers accept nothing else.

    ``lot_outcome`` records are internal: they are never published, logged or shown per row.
    """

    __slots__ = ("_source", "_kind", "_fields")

    def __init__(self, seal: object, source: Source, kind: str, fields: dict[str, object]):
        if seal is not _SEAL:
            raise TypeError("records are built by the privacy filter only")
        if not fields.keys() <= ALLOWED[source, kind]:
            raise ValueError("field outside the allowlist")
        self._source = source
        self._kind = kind
        self._fields = MappingProxyType(dict(fields))

    def __init_subclass__(cls) -> None:
        raise TypeError("Record cannot be subclassed")

    @property
    def source(self) -> Source:
        """Source the record came from."""
        return self._source

    @property
    def kind(self) -> str:
        """Record kind within the source."""
        return self._kind

    @property
    def fields(self) -> Mapping[str, object]:
        """Read-only field values."""
        return self._fields

    def __repr__(self) -> str:
        return f"Record({self._source}, {self._kind})"


def seal(source: Source, kind: str, fields: dict[str, object]) -> Record:
    """Build a record. For the filter module only."""
    return Record(_SEAL, source, kind, fields)


@dataclass(frozen=True)
class Drop:
    """A dropped record: nothing about it is kept except its source and reason."""

    source: Source
    reason: Reason


class DropCounter:
    """Count dropped records per source, day and reason, the only trace a drop leaves."""

    def __init__(self) -> None:
        self._counts: Counter[tuple[Source, date, Reason]] = Counter()

    def add(self, drop: Drop, day: date) -> None:
        """Count one drop on the day the data was published or retrieved."""
        self._counts[drop.source, day, drop.reason] += 1

    @property
    def counts(self) -> Mapping[tuple[Source, date, Reason], int]:
        """A read-only copy of the counters."""
        return MappingProxyType(dict(self._counts))
