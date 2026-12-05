"""Audit a bundled synthetic CSV through the Python API."""

import csv
import json
from pathlib import Path

from panelaudit import audit_rows


def main() -> None:
    source = Path(__file__).with_name("dirty_panel.csv")
    with source.open(encoding="utf-8-sig", newline="") as handle:
        report = audit_rows(
            csv.DictReader(handle),
            entity="firm",
            period="year",
            numeric_columns=("revenue",),
            expected_periods=(2020, 2021, 2022),
        )
    print(json.dumps(report.to_dict(), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
