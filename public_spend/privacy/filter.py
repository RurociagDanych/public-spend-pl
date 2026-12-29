"""Turn one parsed record into an allowlisted record or a drop.

Parsers pass plain mappings that use the output field names, with each party as a nested mapping
under its role (``buyer``, ``winner``, ``beneficiary``). Only listed fields are read, so anything
else never leaves this module. No function raises or logs, so no value can end up in a message.
"""

from __future__ import annotations

from collections.abc import Callable, Container, Mapping
from functools import wraps

from public_spend.privacy import values
from public_spend.privacy.contract import contract_parts
from public_spend.privacy.identifiers import normalise_nip, normalise_regon
from public_spend.privacy.party import Standing, judge, local_government, register_drop_reason
from public_spend.privacy.records import MASKED, Drop, Reason, Record, Source, seal
from public_spend.privacy.text import clean

# Bump whenever a privacy rule changes what is masked or dropped.
FILTER_VERSION = 2

_PARTY: dict[str, values.Validator] = {
    "name": clean,
    "nip": normalise_nip,
    "regon": normalise_regon,
    "country": values.country,
    "locality": values.locality,
    "voivodeship": values.voivodeship,
}
_AWARD: dict[str, values.Validator] = {
    "lot_number": values.lot_number,
    "cpv": values.cpv,
    "value": values.amount,
    "currency": values.currency,
    "published_on": values.iso_date,
}


class _Dropped(Exception):
    def __init__(self, reason: Reason):
        super().__init__(reason.value)
        self.reason = reason


def _guarded(source: Source) -> Callable[..., Callable[..., Record | Drop]]:
    """Turn every failure into a drop: a traceback could quote a value."""

    def decorate(build: Callable[..., Record]) -> Callable[..., Record | Drop]:
        @wraps(build)
        def guarded(parsed: object, known_ids: Container[str] = frozenset()) -> Record | Drop:
            try:
                return build(parsed, known_ids)
            except _Dropped as dropped:
                return Drop(source, dropped.reason)
            except Exception:
                return Drop(source, Reason.FILTER_ERROR)

        return guarded

    return decorate


def _read(
    parsed: Mapping, rules: Mapping[str, values.Validator], required: tuple[str, ...]
) -> dict[str, object]:
    """Read the listed fields; every key is present, so records of one kind share their keys."""
    if not isinstance(parsed, Mapping):
        raise _Dropped(Reason.MALFORMED)
    fields = {name: rule(parsed.get(name)) for name, rule in rules.items()}
    if any(fields[name] is None for name in required):
        raise _Dropped(Reason.MALFORMED)
    return fields


def _party(party: object, role: str, known_ids: Container[str]) -> dict[str, object]:
    """The fields of a party: all, the name alone, or the marker of a masked person."""
    judged = judge(party, known_ids, role == "buyer")
    if judged is None:
        raise _Dropped(Reason.MALFORMED)
    standing, name = judged
    fields = dict.fromkeys(_PARTY)
    if standing is Standing.ENTITY:
        fields = {field: rule(party.get(field)) for field, rule in _PARTY.items()}
    elif standing is Standing.UNPROVEN:
        # A country names nobody, and without it the party would count as a Polish one.
        fields["country"] = values.country(party.get("country"))
    fields["name"] = MASKED if standing is Standing.PERSON else name
    return {f"{role}_{field}": value for field, value in fields.items()}


@_guarded(Source.KRS)
def krs_company(parsed: Mapping, known_ids: Container[str]) -> Record:
    """A company from the KRS register, without a street address or a country."""
    rules = {
        "krs": values.krs,
        "registered_on": values.iso_date,
        "last_entry_on": values.iso_date,
        "legal_form": values.legal_form,
        "pkd_main": values.pkd,
        "status": values.company_status,
    }
    fields = _read(parsed, rules, ("krs",))
    reason = register_drop_reason(parsed, fields["legal_form"] in values.LEGAL_ENTITY_FORMS)
    if reason:
        raise _Dropped(reason)
    fields |= {name: rule(parsed.get(name)) for name, rule in _PARTY.items() if name != "country"}
    return seal(Source.KRS, "company", fields)


@_guarded(Source.KRS)
def krs_lookup(parsed: Mapping, known_ids: Container[str]) -> Record:
    """A requested KRS number that gave no extract, with how the request ended."""
    rules = {"krs": values.krs, "outcome": values.lookup_outcome}
    return seal(Source.KRS, "lookup", _read(parsed, rules, ("krs", "outcome")))


@_guarded(Source.KRS)
def krs_batch(parsed: Mapping, known_ids: Container[str]) -> Record:
    """The cost of one run of KRS numbers: when, how many requests and how long."""
    required = {"retrieved_on": values.iso_date, "requests": values.count, "seconds": values.count}
    rules = required | {"numbers": values.count}
    return seal(Source.KRS, "batch", _read(parsed, rules, tuple(required)))


@_guarded(Source.EU_FUNDS)
def eu_funds_project(parsed: Mapping, known_ids: Container[str]) -> Record:
    """An EU Funds project with its beneficiary. The voivodeships are where it is carried out."""
    rules = {
        "contract_number": values.contract_number,
        "programme": values.programme,
        "fund": values.fund,
        "value": values.amount,
        "eu_amount": values.amount,
        "currency": values.currency,
        "started_on": values.iso_date,
        "ended_on": values.iso_date,
        "voivodeships": values.voivodeships,
    }
    fields = _read(parsed, rules, ("contract_number",))
    beneficiary = parsed.get("beneficiary")
    if isinstance(beneficiary, Mapping):
        owner = local_government(beneficiary.get("name"))
        # Only the local government is stored, so no text after the slash can name a person.
        beneficiary = {"name": owner} if owner else beneficiary
    fields |= _party(beneficiary, "beneficiary", known_ids)
    return seal(Source.EU_FUNDS, "project", fields)


@_guarded(Source.EU_FUNDS)
def eu_funds_counter(parsed: Mapping, known_ids: Container[str]) -> Record:
    """How many rows one list file had; names and counts only."""
    rules = {"counter": values.row_counter, "count": values.count}
    return seal(Source.EU_FUNDS, "counter", _read(parsed, rules, tuple(rules)))


@_guarded(Source.BZP)
def bzp_notice(parsed: Mapping, known_ids: Container[str]) -> Record:
    """A BZP contract notice. Result notices are refused: they are stored as awards."""
    rules = {
        "notice_number": values.bzp_notice_number,
        "notice_type": values.contract_notice_type,
        "published_on": values.iso_date,
        "cpv": values.cpv,
        "procedure_type": values.procedure_type,
        "order_type": values.order_type,
        "buyer_type": values.procedure_type,
        "lot_count": values.count,
        "offer_deadline": values.iso_date,
        "offer_deadline_at": values.clock_time,
        "title": values.title,
        "deposit_required": values.flag,
        "performance_bond_required": values.flag,
        "variants_allowed": values.flag,
        "framework": values.flag,
        "value": values.amount,
        "currency": values.currency,
    }
    fields = _read(parsed, rules, ("notice_number", "notice_type", "published_on"))
    fields |= contract_parts(parsed)
    fields |= _party(parsed.get("buyer"), "buyer", known_ids)
    return seal(Source.BZP, "contract_notice", fields)


@_guarded(Source.BZP)
def bzp_deadline_change(parsed: Mapping, known_ids: Container[str]) -> Record:
    """The moved deadline for offers of a BZP contract notice; both times are those of Warsaw."""
    rules = {
        "changed_notice_number": values.bzp_notice_number,
        "published_at": values.clock_time,
        "offer_deadline_at": values.clock_time,
    }
    return seal(Source.BZP, "deadline_change", _read(parsed, rules, tuple(rules)))


@_guarded(Source.BZP)
def bzp_award(parsed: Mapping, known_ids: Container[str]) -> Record:
    """One winner of a BZP lot; dropped only when the buyer or the winner has no name at all."""
    rules = {
        "notice_number": values.bzp_notice_number,
        "contract_notice_number": values.bzp_notice_number,
        "concluded_on": values.iso_date,
        "joint_bid": values.flag,
        "framework": values.flag,
        "offer_price": values.amount,
        "offer_currency": values.currency,
        **_AWARD,
    }
    fields = _read(parsed, rules, ("notice_number", "published_on"))
    for role in ("buyer", "winner"):
        fields |= _party(parsed.get(role), role, known_ids)
    return seal(Source.BZP, "award", fields)


@_guarded(Source.BZP)
def bzp_lot_outcome(parsed: Mapping, known_ids: Container[str]) -> Record:
    """The internal result of one BZP lot, the same whoever won. No party is read.

    The contract notice number is absent when the result names none. Parsers pass 1 as the lot
    number of an undivided tender.
    """
    rules = {
        "contract_notice_number": values.bzp_notice_number,
        "lot_number": values.lot_number,
        "cpv": values.cpv,
        "outcome": values.outcome,
        "offers": values.offers,
        "published_on": values.iso_date,
    }
    required = ("lot_number", "outcome", "published_on")
    fields = _read(parsed, rules, required)
    own_number = values.bzp_notice_number(parsed.get("notice_number")) or ""
    # The first 17 characters: the same notice is written with and without a "/01" version.
    contract_number = fields["contract_notice_number"]
    if contract_number and contract_number[:17] == own_number[:17]:
        raise _Dropped(Reason.MALFORMED)
    cancelled = fields["outcome"] == "cancelled"
    basis = values.cancellation_basis(parsed.get("cancellation_basis")) if cancelled else None
    return seal(Source.BZP, "lot_outcome", fields | {"cancellation_basis": basis})


@_guarded(Source.BZP)
def bzp_counter(parsed: Mapping, known_ids: Container[str]) -> Record:
    """How often something happened while one day was read; names and counts only."""
    rules = {"counter": values.counter, "count": values.count}
    return seal(Source.BZP, "counter", _read(parsed, rules, tuple(rules)))


@_guarded(Source.TED)
def ted_counter(parsed: Mapping, known_ids: Container[str]) -> Record:
    """How many notices one day listed and how many were unreadable; names and counts only."""
    rules = {"counter": values.counter, "count": values.count}
    return seal(Source.TED, "counter", _read(parsed, rules, tuple(rules)))


@_guarded(Source.TED)
def ted_award(parsed: Mapping, known_ids: Container[str]) -> Record:
    """One winner of a TED award notice; dropped only when a party has no name at all.

    A party that the source flags as ``natural_person`` is masked whatever its name says.
    """
    rules = {
        "publication_number": values.ted_publication_number,
        "notice_id": values.ted_notice_id,
        "changes_notice": values.ted_notice_reference,
        "procedure_id": values.ted_procedure_id,
        "tender_id": values.ted_tender_id,
        "tenderers": values.count,
        "framework": values.flag,
        "awarded_on": values.iso_date,
        "concluded_on": values.iso_date,
        "notice_value": values.amount,
        "notice_currency": values.currency,
        **_AWARD,
    }
    fields = _read(parsed, rules, ("publication_number", "published_on"))
    for role in ("buyer", "winner"):
        fields |= _party(parsed.get(role), role, known_ids)
    return seal(Source.TED, "award", fields)
