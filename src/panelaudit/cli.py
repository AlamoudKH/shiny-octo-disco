"""Command line interface for auditing local CSV files."""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import tempfile
from collections.abc import Iterator
from contextlib import nullcontext
from pathlib import Path
from typing import TextIO

from . import __version__
from .core import AuditReport, audit_rows


def _expected_periods(value: str) -> list[int]:
    match = re.fullmatch(r"([+-]?[0-9]+):([+-]?[0-9]+)", value)
    if not match:
        raise argparse.ArgumentTypeError(
            "use an inclusive integer range, e.g. 2020:2022"
        )
    start, stop = (int(part) for part in match.groups())
    if stop < start or stop - start >= 100_000:
        raise argparse.ArgumentTypeError("range must contain 1 to 100000 periods")
    return list(range(start, stop + 1))


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Check entity-period panel data in a local UTF-8 CSV file."
    )
    parser.add_argument("path", help="CSV path, or - to read standard input")
    parser.add_argument("--entity", required=True, help="entity identifier column")
    parser.add_argument("--period", required=True, help="integer period column")
    parser.add_argument(
        "--value",
        action="append",
        default=[],
        help="check for missing values; repeat for multiple columns",
    )
    parser.add_argument(
        "--numeric",
        action="append",
        default=[],
        help="check missing and non-finite/non-numeric values; repeat as needed",
    )
    parser.add_argument(
        "--expected-periods", type=_expected_periods, metavar="START:END"
    )
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument(
        "--output", type=Path, help="write the report to this file instead of stdout"
    )
    parser.add_argument(
        "--sample-limit",
        type=int,
        default=20,
        help="maximum row numbers per finding (default: 20)",
    )
    parser.add_argument(
        "--strict", action="store_true", help="also return exit code 1 for warnings"
    )
    parser.add_argument(
        "--version", action="version", version=f"PanelAudit {__version__}"
    )
    return parser


def _records(stream: TextIO) -> tuple[list[str], Iterator[dict[str, str]]]:
    reader = csv.reader(stream, strict=True)
    header = next(reader, None)
    if header is None or not header:
        raise ValueError("CSV must have a header row")
    header[0] = header[0].removeprefix("\ufeff")
    if any(not name.strip() for name in header):
        raise ValueError("CSV header names must not be blank")
    if len(header) != len(set(header)):
        raise ValueError("CSV header names must be unique")

    def records() -> Iterator[dict[str, str]]:
        for row_number, row in enumerate(reader, start=1):
            if len(row) != len(header):
                raise ValueError(
                    f"data row {row_number} has a different field count from the header"
                )
            yield dict(zip(header, row, strict=True))

    return header, records()


def _text_report(report: AuditReport) -> str:
    data = report.to_dict()
    summary = data["summary"]
    lines = [
        "PanelAudit report",
        f"Rows: {summary['row_count']} | Entities: {summary['entity_count']} | Periods: {summary['period_count']}",
        f"Balanced keys: {'yes' if summary['balanced'] else 'no'}",
        f"Duplicate keys: {summary['duplicate_key_count']} | Internal gaps: {summary['gap_count']} | Missing combinations: {summary['missing_combinations']}",
    ]
    if not data["issues"]:
        lines.append("No findings.")
    for issue in data["issues"]:
        rows = ", ".join(map(str, issue["row_numbers"]))
        suffix = f" (sample data rows: {rows})" if rows else ""
        lines.append(
            f"{issue['severity'].upper()} {issue['code']}: {issue['count']} — {issue['message']}{suffix}"
        )
    return "\n".join(lines) + "\n"


def _write_atomic(path: Path, text: str) -> None:
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=path.parent, delete=False
        ) as stream:
            temporary = stream.name
            stream.write(text)
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    """Return 0 for a passing audit, 1 for findings, or 2 for invalid input."""
    args = _parser().parse_args(argv)
    try:
        if args.output is not None and args.path == "-" and args.output.exists():
            try:
                input_stat = os.fstat(sys.stdin.fileno())
            except (AttributeError, OSError, ValueError):
                input_stat = None
            if input_stat is not None and os.path.samestat(
                input_stat, args.output.stat()
            ):
                raise ValueError("report output must differ from the input dataset")
        if args.output is not None and args.path != "-":
            source = Path(args.path)
            if source.resolve() == args.output.resolve() or (
                args.output.exists() and source.samefile(args.output)
            ):
                raise ValueError("report output must differ from the input dataset")
        context = (
            nullcontext(sys.stdin)
            if args.path == "-"
            else open(args.path, encoding="utf-8-sig", newline="")
        )
        with context as stream:
            header, records = _records(stream)
            requested = [args.entity, args.period, *args.value, *args.numeric]
            if any(name not in header for name in requested):
                raise ValueError(
                    "one or more selected columns are absent from the CSV header"
                )
            report = audit_rows(
                records,
                entity=args.entity,
                period=args.period,
                value_columns=args.value,
                numeric_columns=args.numeric,
                expected_periods=args.expected_periods,
                sample_limit=args.sample_limit,
            )
        content = (
            json.dumps(report.to_dict(), indent=2, allow_nan=False) + "\n"
            if args.format == "json"
            else _text_report(report)
        )
        if args.output is None:
            sys.stdout.write(content)
        else:
            _write_atomic(args.output, content)
        return int(report.has_errors or (args.strict and report.has_warnings))
    except (OSError, UnicodeError, csv.Error, ValueError, TypeError) as error:
        print(f"panelaudit: {error}", file=sys.stderr)
        return 2
