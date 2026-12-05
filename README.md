# PanelAudit

[![CI](https://github.com/khaledaabalkhail-max/shiny-octo-disco/actions/workflows/ci.yml/badge.svg)](https://github.com/khaledaabalkhail-max/shiny-octo-disco/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

PanelAudit checks the structure and selected values of panel datasets: records that identify an entity, such as a firm, at an integer time period. It provides a Python library and a command-line tool, with no runtime dependencies.

Use it before merging data or estimating a model to find duplicate entity-period keys, incomplete coverage, internal time gaps, missing values, and invalid numeric cells. Reports describe findings; PanelAudit never changes the input data.

Version **0.1.0** is an initial implementation. It was created from scratch with AI assistance; no earlier starter archive was recovered. The project does not claim external adoption, community contributions, or eligibility for any third-party program.

## Install

Python 3.10 or later is required. Install from this repository:

```sh
git clone https://github.com/khaledaabalkhail-max/shiny-octo-disco.git
cd shiny-octo-disco
python -m venv .venv
source .venv/bin/activate
python -m pip install .
```

On Windows, activate the environment with `.venv\Scripts\activate` instead. This project is distributed through GitHub; these instructions do not assume a PyPI release.

## Try the examples

The included CSV files contain only synthetic firm records.

```sh
panelaudit examples/clean_panel.csv --entity firm --period year --numeric revenue
```

The clean example has two firms, three periods, and six unique observations. It is balanced and has no findings.

```sh
panelaudit examples/dirty_panel.csv --entity firm --period year --numeric revenue --format json
```

The dirty example deliberately contains a duplicate key, an internal time gap, a blank measurement, an invalid number, and a missing firm identifier. This command exits with status `1` because it finds errors.

To check a defined study window and save a JSON report:

```sh
panelaudit examples/clean_panel.csv --entity firm --period year \
  --numeric revenue --expected-periods 2020:2022 \
  --format json --output report.json
```

`python -m panelaudit` accepts the same arguments as `panelaudit`.

## What gets checked

| Check | Finding | Meaning |
| --- | --- | --- |
| Key completeness | `missing_key` (error) | An entity or period is missing. |
| Period format | `invalid_period` (error) | A period is not an integer or integer string. |
| Key uniqueness | `duplicate_key` (error) | Multiple rows share a normalized entity-period key. |
| Selected measurements | `missing_value` (warning) | A selected value is missing. |
| Numeric measurements | `invalid_numeric` (error) | A nonmissing numeric value is not a finite number. |
| Consecutive time coverage | `internal_gap` (warning) | An entity skips an integer period between its first and last period. |
| Panel coverage | `unbalanced_panel` (warning) | At least one entity-period combination in the comparison grid is missing. |
| Requested time window | `unexpected_period` (warning) | An observed period falls outside the requested periods. |
| Data presence | `empty_dataset` (warning) | There are no data rows. |

The comparison grid is the observed entities crossed with `expected_periods` when supplied, otherwise the union of observed valid periods. A panel is reported as **balanced** only when it is nonempty, has no missing or invalid keys, has no duplicate keys, and has no missing combinations in that grid. Measurement findings do not change this structural balance flag. Unexpected periods are reported separately.

An internal gap is different from an unbalanced panel. If every entity has observations in 2020 and 2022, they have matching coverage but each skips 2021. To require 2021 as well, supply `--expected-periods 2020:2022`.

## Command-line options

```text
panelaudit PATH --entity COLUMN --period COLUMN
  [--value COLUMN] [--numeric COLUMN]
  [--expected-periods START:END]
  [--format text|json] [--output PATH]
  [--sample-limit N] [--strict]
```

- Repeat `--value` to check multiple columns for missing values.
- Repeat `--numeric` to check multiple columns for missing values and finite numeric values.
- Use `-` as `PATH` to read CSV from standard input.
- `--expected-periods` supplies an inclusive integer range, such as `2020:2022`, containing at most 100,000 periods.
- `--sample-limit` caps the row-number samples in each grouped finding; its default is `20`. Counts remain complete.
- `--strict` makes warnings produce a failing exit status as well as errors.
- `--format json` produces a machine-readable report suitable for scripts.
- `--output` writes the report to a file instead of standard output, replacing an existing report. It rejects a destination that is the input dataset itself.

| Exit status | Meaning |
| --- | --- |
| `0` | No errors; warnings are allowed unless `--strict` is set. |
| `1` | Findings include errors, or warnings with `--strict`. |
| `2` | An input, configuration, or file-writing problem prevented the audit. |

CSV input must have a header and use UTF-8, optionally with a byte-order mark. Required columns must exist. Periods accept signed integer strings such as `2020` or `-1`; decimal strings, dates, and floating-point periods are not accepted. Convert quarterly or monthly labels to a documented integer sequence before auditing them.

## Python library

```python
from panelaudit import audit_rows

rows = [
    {"firm": "Aster", "year": 2020, "revenue": "100.0"},
    {"firm": "Aster", "year": 2022, "revenue": "125.0"},
]
report = audit_rows(
    rows,
    entity="firm",
    period="year",
    numeric_columns=("revenue",),
    expected_periods=(2020, 2021, 2022),
)
print(report.to_dict())
print(report.has_errors, report.has_warnings)
```

`audit_rows` accepts an iterable of mappings, including a generator. Entity identifiers may be strings or integers; strings are trimmed and integers are converted to strings for key comparisons. Periods must be integers or integer strings, and booleans are not valid periods or numeric measurements. Missing values include `None`, blank strings, and nonfinite numeric floating-point values. Nonmissing numeric values must parse to finite numbers. Literal strings such as `NA` and `nan` are not automatically treated as missing; they are invalid numeric values when a numeric check is requested. In the Python API, raw floating-point NaN and infinity are treated as missing.

Numeric columns automatically receive missing-value checks. Use `value_columns=("sector",)` for other measurement columns. Configuration errors or absent required columns raise `ValueError` rather than returning a partial audit.

If you already use pandas, pass `df.to_dict("records")`; pandas is not a PanelAudit dependency. See [the runnable example](examples/audit_example.py).

## Reports and data handling

Reports use schema version `1.0` and contain a `summary` and grouped `issues`. Summary counts include rows, entities, valid periods, duplicate key groups, missing measurements, internal gaps, and missing combinations. Issue row numbers count data records starting at `1`, excluding the header; they are not physical line numbers when a CSV record spans multiple lines.

Reports omit entity identifiers and raw cell values. They still contain aggregate counts, observed periods, and sampled row positions, which may reveal information about a dataset. Review a report before sharing it. The audit runs locally and has no network or upload functionality.

PanelAudit does not impute values, deduplicate records, estimate models, test causality, or establish that research conclusions are valid. It currently supports integer periods and in-memory bookkeeping of observed keys; very large datasets may require a future streaming or database-backed approach.

## Development and contributions

```sh
python -m pip install -e '.[dev]'
python -m unittest discover -s tests
ruff check .
ruff format --check .
python -m build
```

GitHub Actions runs the repository's automated checks. See [CONTRIBUTING.md](CONTRIBUTING.md) for the contribution process and [SECURITY.md](SECURITY.md) for reporting security issues.

Useful next work includes date and quarter period adapters, configurable missing-value tokens, larger-dataset benchmarks, and report schema stability. These are planned directions, not existing features. Bug reports and improvements should use public or synthetic data.

## License

PanelAudit is open source under the [MIT License](LICENSE).
