"""Audit entity/period records without modifying or exposing source cell values.

Periods are integers, such as years or ordinal months. An audit checks data
structure and selected measurements; it does not validate statistical models.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from heapq import nsmallest
from typing import Any

_INTEGER = re.compile(r"[+-]?[0-9]+\Z")


@dataclass(frozen=True)
class Issue:
    """One grouped finding; row numbers start at one, excluding CSV headers."""

    code: str
    severity: str
    count: int
    message: str
    row_numbers: tuple[int, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible representation without source values."""
        return {
            "code": self.code,
            "severity": self.severity,
            "count": self.count,
            "message": self.message,
            "row_numbers": list(self.row_numbers),
        }


@dataclass(frozen=True)
class AuditReport:
    """Counts and grouped findings produced by :func:`audit_rows`."""

    summary: dict[str, Any]
    issues: tuple[Issue, ...]

    @property
    def has_errors(self) -> bool:
        """Whether any finding is an error."""
        return any(issue.severity == "error" for issue in self.issues)

    @property
    def has_warnings(self) -> bool:
        """Whether any finding is a warning."""
        return any(issue.severity == "warning" for issue in self.issues)

    def to_dict(self) -> dict[str, Any]:
        """Return the versioned JSON report schema.

        Reports omit entity identifiers and source measurement values. Counts,
        period values, and sampled row positions are still potentially sensitive.
        """
        summary = dict(self.summary)
        summary["periods"] = list(summary["periods"])
        return {
            "schema_version": "1.0",
            "summary": summary,
            "issues": [issue.to_dict() for issue in self.issues],
        }


def _column_name(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Column names must be nonblank strings.")
    return value


def _column_list(values: Sequence[str], label: str) -> tuple[str, ...]:
    if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
        raise ValueError(f"{label} must be a sequence of column names.")
    return tuple(dict.fromkeys(_column_name(value) for value in values))


def _missing(value: object) -> bool:
    return (
        value is None
        or (isinstance(value, str) and not value.strip())
        or (isinstance(value, float) and not math.isfinite(value))
    )


def _parse_period(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and _INTEGER.fullmatch(value.strip()):
        try:
            return int(value.strip())
        except ValueError:
            # Python limits conversion of unusually large integer strings.
            return None
    return None


def _numeric(value: object) -> bool:
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        return False
    if isinstance(value, str):
        value = value.strip()
        # Decimal accepts underscores, which are not a plain decimal value.
        if "_" in value:
            return False
    try:
        return Decimal(str(value)).is_finite()
    except (InvalidOperation, ValueError):
        return False


def audit_rows(
    rows: Iterable[Mapping[str, object]],
    *,
    entity: str,
    period: str,
    value_columns: Sequence[str] = (),
    numeric_columns: Sequence[str] = (),
    expected_periods: Sequence[int] | None = None,
    sample_limit: int = 20,
) -> AuditReport:
    """Check panel records and return a deterministic, aggregate report.

    ``entity`` values must be strings or integers. Strings are stripped and
    integer identifiers are converted to strings. ``period`` accepts integers
    and signed integer strings; booleans and floating point periods are invalid.
    Every selected column must exist in every row. Missing cells are ``None``,
    whitespace-only strings, or nonfinite floats. Literal strings such as
    ``"NA"`` are not silently converted to missing values.

    ``numeric_columns`` are also checked for missing values. Nonmissing numeric
    cells must contain a finite decimal number. Missing measurements and invalid
    numbers do not affect the structural ``balanced`` flag.

    With ``expected_periods``, completeness uses that explicitly supplied set;
    otherwise it uses the union of valid observed periods. Internal gaps count
    absent integers between each entity's first and last observed periods.
    No missing rows or periods are synthesized. Invalid-key rows are excluded
    from entity, period, gap, and completeness calculations.

    ``row_numbers`` sample the first affected data rows, capped independently
    per finding. Aggregate gap and completeness findings have no row positions.
    Invalid configuration or inconsistent row schemas raise ``ValueError``.
    """
    entity = _column_name(entity)
    period = _column_name(period)
    if entity == period:
        raise ValueError("Entity and period columns must be different.")
    values = _column_list(value_columns, "value_columns")
    numerics = _column_list(numeric_columns, "numeric_columns")
    checked_values = tuple(dict.fromkeys((*values, *numerics)))
    required = tuple(dict.fromkeys((entity, period, *checked_values)))
    if (
        isinstance(sample_limit, bool)
        or not isinstance(sample_limit, int)
        or sample_limit < 0
    ):
        raise ValueError("sample_limit must be a nonnegative integer.")
    expected: set[int] | None = None
    if expected_periods is not None:
        if isinstance(expected_periods, (str, bytes)) or not isinstance(
            expected_periods, Sequence
        ):
            raise ValueError(
                "expected_periods must be a nonempty sequence of unique integers."
            )
        if not expected_periods or any(
            isinstance(p, bool) or not isinstance(p, int) for p in expected_periods
        ):
            raise ValueError(
                "expected_periods must be a nonempty sequence of unique integers."
            )
        expected = set(expected_periods)
        if len(expected) != len(expected_periods):
            raise ValueError("expected_periods must contain unique integers.")

    counts: dict[str, int] = defaultdict(int)
    samples: dict[str, list[int]] = defaultdict(list)
    key_counts: dict[tuple[str, int], int] = defaultdict(int)
    key_rows: dict[tuple[str, int], list[int]] = defaultdict(list)
    entity_periods: dict[str, set[int]] = defaultdict(set)
    all_periods: set[int] = set()
    row_count = 0
    valid_key_rows = 0

    def record(code: str, row_number: int, count: int = 1) -> None:
        counts[code] += count
        if len(samples[code]) < sample_limit and (
            not samples[code] or samples[code][-1] != row_number
        ):
            samples[code].append(row_number)

    for row_number, row in enumerate(rows, start=1):
        if not isinstance(row, Mapping):
            raise ValueError(f"Data row {row_number} must be a mapping.")
        absent = [column for column in required if column not in row]
        if absent:
            raise ValueError(
                f"Data row {row_number} is missing required columns: {', '.join(absent)}."
            )
        row_count += 1
        raw_entity, raw_period = row[entity], row[period]
        missing_entity = _missing(raw_entity)
        missing_period = _missing(raw_period)
        if not missing_entity and (
            isinstance(raw_entity, bool) or not isinstance(raw_entity, (str, int))
        ):
            raise ValueError(
                f"Entity identifiers in data row {row_number} must be strings or integers."
            )
        parsed_period = None if missing_period else _parse_period(raw_period)
        if missing_entity or missing_period:
            record("missing_key", row_number)
        if not missing_period and parsed_period is None:
            record("invalid_period", row_number)

        for column in checked_values:
            if _missing(row[column]):
                record("missing_value", row_number)
            elif column in numerics and not _numeric(row[column]):
                record("invalid_numeric", row_number)

        if missing_entity or missing_period or parsed_period is None:
            continue
        normalized_entity = str(raw_entity).strip()
        key = (normalized_entity, parsed_period)
        key_counts[key] += 1
        if len(key_rows[key]) < sample_limit:
            key_rows[key].append(row_number)
        entity_periods[normalized_entity].add(parsed_period)
        all_periods.add(parsed_period)
        valid_key_rows += 1
        if expected is not None and parsed_period not in expected:
            record("unexpected_period", row_number)

    duplicate_keys = [key for key, count in key_counts.items() if count > 1]
    counts["duplicate_key"] = len(duplicate_keys)
    samples["duplicate_key"] = nsmallest(
        sample_limit,
        (position for key in duplicate_keys for position in key_rows[key]),
    )

    gap_count = sum(
        max(periods) - min(periods) + 1 - len(periods)
        for periods in entity_periods.values()
    )
    target_periods = all_periods if expected is None else expected
    missing_combinations = len(entity_periods) * len(target_periods) - sum(
        len(periods & target_periods) for periods in entity_periods.values()
    )
    counts["internal_gap"] = gap_count
    counts["unbalanced_panel"] = missing_combinations
    counts["empty_dataset"] = int(row_count == 0)
    balanced = bool(row_count) and not any(
        (
            counts["missing_key"],
            counts["invalid_period"],
            counts["duplicate_key"],
            missing_combinations,
        )
    )
    summary = {
        "row_count": row_count,
        "valid_key_rows": valid_key_rows,
        "entity_count": len(entity_periods),
        "period_count": len(all_periods),
        "periods": sorted(all_periods),
        "duplicate_key_count": counts["duplicate_key"],
        "missing_key_rows": counts["missing_key"],
        "invalid_period_rows": counts["invalid_period"],
        "missing_value_cells": counts["missing_value"],
        "invalid_numeric_cells": counts["invalid_numeric"],
        "gap_count": gap_count,
        "missing_combinations": missing_combinations,
        "balanced": balanced,
    }
    definitions = (
        ("missing_key", "error", "Rows have a missing entity or period key."),
        (
            "invalid_period",
            "error",
            "Rows have a period that is not an integer or integer string.",
        ),
        (
            "duplicate_key",
            "error",
            "Entity-period key groups contain more than one row.",
        ),
        (
            "invalid_numeric",
            "error",
            "Nonmissing selected numeric cells are not finite decimal numbers.",
        ),
        ("missing_value", "warning", "Selected measurement cells are missing."),
        (
            "internal_gap",
            "warning",
            "Integer periods are absent between an entity's first and last observations.",
        ),
        (
            "unbalanced_panel",
            "warning",
            "Entity-period combinations are absent from the target period set.",
        ),
        ("empty_dataset", "warning", "The dataset contains no data rows."),
        (
            "unexpected_period",
            "warning",
            "Valid-key rows contain periods outside the expected period set.",
        ),
    )
    issues = tuple(
        Issue(code, severity, counts[code], message, tuple(samples.get(code, ())))
        for code, severity, message in definitions
        if counts[code]
    )
    return AuditReport(summary, issues)
