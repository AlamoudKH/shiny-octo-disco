"""Behavioral tests for the dependency-free panel audit API."""

import copy
import json
import random
import unittest
from decimal import Decimal

from panelaudit import audit_rows


def audit(rows, **kwargs):
    return audit_rows(rows, entity="firm", period="year", **kwargs)


def issues_by_code(report):
    return {issue["code"]: issue for issue in report.to_dict()["issues"]}


class PanelAuditTests(unittest.TestCase):
    def test_complete_panel_has_no_findings(self):
        rows = [
            {"firm": firm, "year": year, "sales": "12.5"}
            for firm in ("a", "b")
            for year in (2020, 2021)
        ]
        report = audit(rows, numeric_columns=["sales"])
        self.assertFalse(report.has_errors)
        self.assertFalse(report.has_warnings)
        result = report.to_dict()
        self.assertEqual(result["schema_version"], "1.0")
        self.assertEqual(result["issues"], [])
        self.assertEqual(result["summary"]["row_count"], 4)
        self.assertEqual(result["summary"]["valid_key_rows"], 4)
        self.assertEqual(result["summary"]["entity_count"], 2)
        self.assertEqual(result["summary"]["period_count"], 2)
        self.assertEqual(result["summary"]["periods"], [2020, 2021])
        self.assertTrue(result["summary"]["balanced"])

    def test_observed_period_union_defines_default_balance(self):
        report = audit(
            [
                {"firm": "a", "year": 2020},
                {"firm": "a", "year": 2022},
            ]
        )
        summary = report.to_dict()["summary"]
        self.assertEqual(summary["gap_count"], 1)
        self.assertEqual(summary["missing_combinations"], 0)
        self.assertTrue(summary["balanced"])
        self.assertIn("internal_gap", issues_by_code(report))

    def test_internal_gaps_and_cross_entity_imbalance_are_separate(self):
        report = audit(
            [
                {"firm": "a", "year": 2020},
                {"firm": "a", "year": 2022},
                {"firm": "b", "year": 2020},
                {"firm": "b", "year": 2021},
                {"firm": "b", "year": 2022},
            ]
        )
        summary = report.to_dict()["summary"]
        self.assertEqual(summary["gap_count"], 1)
        self.assertEqual(summary["missing_combinations"], 1)
        self.assertFalse(summary["balanced"])
        issues = issues_by_code(report)
        self.assertEqual(issues["internal_gap"]["count"], 1)
        self.assertEqual(issues["unbalanced_panel"]["count"], 1)
        self.assertTrue(report.has_warnings)
        self.assertFalse(report.has_errors)

    def test_expected_periods_reveal_period_absent_from_every_entity(self):
        rows = [
            {"firm": firm, "year": year} for firm in ("a", "b") for year in (2020, 2022)
        ]
        report = audit(rows, expected_periods=[2020, 2021, 2022])
        summary = report.to_dict()["summary"]
        self.assertEqual(summary["missing_combinations"], 2)
        self.assertEqual(summary["gap_count"], 2)
        self.assertFalse(summary["balanced"])

    def test_unexpected_periods_are_counted_without_rejecting_rows(self):
        report = audit(
            [
                {"firm": "a", "year": 2019},
                {"firm": "a", "year": 2020},
                {"firm": "b", "year": 2019},
            ],
            expected_periods=[2020],
        )
        issue = issues_by_code(report)["unexpected_period"]
        self.assertEqual(issue["count"], 2)
        self.assertEqual(issue["severity"], "warning")
        self.assertEqual(issue["row_numbers"], [1, 3])
        self.assertEqual(report.to_dict()["summary"]["valid_key_rows"], 3)

    def test_duplicates_count_key_groups_not_extra_rows(self):
        report = audit(
            [
                {"firm": "a", "year": 2020},
                {"firm": "a", "year": 2020},
                {"firm": "a", "year": 2020},
                {"firm": "b", "year": 2020},
                {"firm": "b", "year": 2020},
            ]
        )
        summary = report.to_dict()["summary"]
        self.assertEqual(summary["duplicate_key_count"], 2)
        self.assertEqual(summary["missing_combinations"], 0)
        self.assertFalse(summary["balanced"])
        issue = issues_by_code(report)["duplicate_key"]
        self.assertEqual(issue["count"], 2)
        self.assertEqual(issue["severity"], "error")
        self.assertEqual(issue["row_numbers"], [1, 2, 3, 4, 5])
        self.assertTrue(report.has_errors)

    def test_normalized_entities_and_integer_period_strings_share_keys(self):
        report = audit(
            [
                {"firm": " 7 ", "year": " +002020 "},
                {"firm": 7, "year": 2020},
            ]
        )
        summary = report.to_dict()["summary"]
        self.assertEqual(summary["entity_count"], 1)
        self.assertEqual(summary["periods"], [2020])
        self.assertEqual(summary["duplicate_key_count"], 1)

    def test_missing_keys_count_each_row_once(self):
        report = audit(
            [
                {"firm": " ", "year": None},
                {"firm": None, "year": 2020},
                {"firm": "a", "year": ""},
                {"firm": "a", "year": 2020},
            ]
        )
        summary = report.to_dict()["summary"]
        self.assertEqual(summary["missing_key_rows"], 3)
        self.assertEqual(summary["valid_key_rows"], 1)
        self.assertEqual(summary["invalid_period_rows"], 0)
        self.assertFalse(summary["balanced"])
        self.assertEqual(
            issues_by_code(report)["missing_key"]["row_numbers"], [1, 2, 3]
        )

    def test_nonfinite_float_keys_are_missing(self):
        report = audit(
            [
                {"firm": "a", "year": float("nan")},
                {"firm": float("inf"), "year": 2020},
            ]
        )
        summary = report.to_dict()["summary"]
        self.assertEqual(summary["missing_key_rows"], 2)
        self.assertEqual(summary["invalid_period_rows"], 0)
        self.assertEqual(summary["valid_key_rows"], 0)

    def test_periods_are_strict_integers(self):
        invalid = [True, 2020.0, "2020.0", "2.02e3", "invalid", "Infinity"]
        report = audit([{"firm": "a", "year": value} for value in invalid])
        summary = report.to_dict()["summary"]
        self.assertEqual(summary["invalid_period_rows"], len(invalid))
        self.assertEqual(summary["valid_key_rows"], 0)
        self.assertEqual(issues_by_code(report)["invalid_period"]["severity"], "error")

    def test_signed_integer_periods_are_sorted_numerically(self):
        report = audit(
            [
                {"firm": "a", "year": "+1"},
                {"firm": "a", "year": "-1"},
                {"firm": "a", "year": "0"},
            ]
        )
        self.assertEqual(report.to_dict()["summary"]["periods"], [-1, 0, 1])
        self.assertTrue(report.to_dict()["summary"]["balanced"])
        self.assertFalse(report.has_errors)

    def test_numeric_selection_also_checks_missing_cells(self):
        values = [None, " ", float("nan"), float("inf"), float("-inf")]
        report = audit(
            [
                {"firm": "a", "year": index, "sales": value}
                for index, value in enumerate(values)
            ],
            numeric_columns=["sales"],
        )
        summary = report.to_dict()["summary"]
        self.assertEqual(summary["missing_value_cells"], 5)
        self.assertEqual(summary["invalid_numeric_cells"], 0)
        self.assertEqual(issues_by_code(report)["missing_value"]["count"], 5)
        self.assertTrue(summary["balanced"])
        self.assertFalse(report.has_errors)

    def test_invalid_numeric_values_are_counted_by_cell(self):
        report = audit(
            [
                {"firm": "a", "year": 2020, "x": "secret-numeric-value", "y": True},
                {"firm": "a", "year": 2021, "x": "NaN", "y": "inf"},
            ],
            numeric_columns=["x", "y"],
        )
        summary = report.to_dict()["summary"]
        self.assertEqual(summary["invalid_numeric_cells"], 4)
        self.assertEqual(summary["missing_value_cells"], 0)
        self.assertTrue(summary["balanced"])
        issue = issues_by_code(report)["invalid_numeric"]
        self.assertEqual(issue["count"], 4)
        self.assertEqual(issue["row_numbers"], [1, 2])
        self.assertTrue(report.has_errors)

    def test_finite_numeric_representations_are_accepted(self):
        values = [0, -2, 1.25, Decimal("3.25"), " -1.5 ", "1e3", "+0"]
        report = audit(
            [
                {"firm": "a", "year": index, "x": value}
                for index, value in enumerate(values)
            ],
            numeric_columns=["x"],
        )
        self.assertFalse(report.has_errors)
        self.assertFalse(report.has_warnings)

    def test_missing_values_count_cells_and_selected_columns_are_deduplicated(self):
        report = audit(
            [
                {"firm": "a", "year": 2020, "x": None, "y": ""},
                {"firm": "a", "year": 2021, "x": "4", "y": ""},
            ],
            value_columns=["x", "x", "y"],
            numeric_columns=["x", "x"],
        )
        self.assertEqual(report.to_dict()["summary"]["missing_value_cells"], 3)
        self.assertEqual(issues_by_code(report)["missing_value"]["row_numbers"], [1, 2])

    def test_sample_limit_caps_locations_not_total_count(self):
        rows = [{"firm": None, "year": 2020} for _ in range(25)]
        report = audit(rows, sample_limit=2)
        issue = issues_by_code(report)["missing_key"]
        self.assertEqual(issue["count"], 25)
        self.assertEqual(issue["row_numbers"], [1, 2])
        zero = issues_by_code(audit(rows, sample_limit=0))["missing_key"]
        self.assertEqual(zero["count"], 25)
        self.assertEqual(zero["row_numbers"], [])

    def test_report_does_not_include_identifiers_or_raw_cell_values(self):
        report = audit(
            [
                {
                    "firm": "private-firm-identifier-773",
                    "year": 2020,
                    "x": "private-cell-885",
                },
                {
                    "firm": "private-firm-identifier-773",
                    "year": 2020,
                    "x": "private-cell-885",
                },
            ],
            numeric_columns=["x"],
        )
        serialized = json.dumps(report.to_dict(), allow_nan=False)
        self.assertNotIn("private-firm-identifier-773", serialized)
        self.assertNotIn("private-cell-885", serialized)

    def test_generator_input_is_supported_without_mutating_records(self):
        rows = [
            {"firm": " a ", "year": "2020", "x": " 1 "},
            {"firm": "a", "year": "2021", "x": "2"},
        ]
        original = copy.deepcopy(rows)
        first = audit((row for row in rows), numeric_columns=["x"]).to_dict()
        second = audit(rows, numeric_columns=["x"]).to_dict()
        self.assertEqual(first, second)
        self.assertEqual(rows, original)
        json.dumps(first, allow_nan=False)

    def test_large_sparse_period_span_uses_arithmetic(self):
        report = audit(
            [
                {"firm": "a", "year": -(10**12)},
                {"firm": "a", "year": 10**12},
            ]
        )
        self.assertEqual(report.to_dict()["summary"]["gap_count"], 2 * 10**12 - 1)
        self.assertEqual(len(report.to_dict()["summary"]["periods"]), 2)

    def test_random_small_panels_match_a_brute_force_reference(self):
        """Check arithmetic aggregates against explicitly enumerated tiny panels."""
        random_source = random.Random(773)
        candidate_pairs = [
            (firm, year) for firm in ("a", "b", "c") for year in range(-2, 3)
        ]
        for case in range(100):
            pairs = [pair for pair in candidate_pairs if random_source.random() < 0.5]
            if pairs and random_source.random() < 0.5:
                pairs.extend(random_source.choices(pairs, k=3))
            random_source.shuffle(pairs)
            rows = [{"firm": firm, "year": year} for firm, year in pairs]
            entities = {firm for firm, _ in pairs}
            observed = {year for _, year in pairs}
            unique_pairs = set(pairs)
            duplicate_groups = sum(pairs.count(pair) > 1 for pair in unique_pairs)
            missing_internal = sum(
                (firm, year) not in unique_pairs
                for firm in entities
                for year in range(
                    min(year for row_firm, year in pairs if row_firm == firm),
                    max(year for row_firm, year in pairs if row_firm == firm) + 1,
                )
            )
            for expected_periods in (None, [-1, 0, 1]):
                with self.subTest(case=case, expected_periods=expected_periods):
                    target = (
                        observed if expected_periods is None else set(expected_periods)
                    )
                    missing_combinations = sum(
                        (firm, year) not in unique_pairs
                        for firm in entities
                        for year in target
                    )
                    summary = audit(rows, expected_periods=expected_periods).to_dict()[
                        "summary"
                    ]
                    self.assertEqual(summary["row_count"], len(pairs))
                    self.assertEqual(summary["valid_key_rows"], len(pairs))
                    self.assertEqual(summary["entity_count"], len(entities))
                    self.assertEqual(summary["periods"], sorted(observed))
                    self.assertEqual(summary["duplicate_key_count"], duplicate_groups)
                    self.assertEqual(summary["gap_count"], missing_internal)
                    self.assertEqual(
                        summary["missing_combinations"], missing_combinations
                    )
                    self.assertEqual(
                        summary["balanced"],
                        bool(pairs)
                        and not duplicate_groups
                        and not missing_combinations,
                    )

    def test_empty_dataset_is_a_warning_and_not_balanced(self):
        report = audit([])
        summary = report.to_dict()["summary"]
        self.assertEqual(summary["row_count"], 0)
        self.assertEqual(summary["entity_count"], 0)
        self.assertEqual(summary["periods"], [])
        self.assertFalse(summary["balanced"])
        self.assertTrue(report.has_warnings)
        self.assertFalse(report.has_errors)
        self.assertIn("empty_dataset", issues_by_code(report))

    def test_every_required_column_must_be_present_in_each_row(self):
        cases = [
            ([{"year": 2020}], {}),
            ([{"firm": "a"}], {}),
            ([{"firm": "a", "year": 2020}], {"value_columns": ["sales"]}),
            ([{"firm": "a", "year": 2020}], {"numeric_columns": ["sales"]}),
            ([{"firm": "a", "year": 2020}, {"year": 2021}], {}),
        ]
        for rows, kwargs in cases:
            with self.subTest(rows=rows, kwargs=kwargs), self.assertRaises(ValueError):
                audit(rows, **kwargs)

    def test_invalid_entity_types_are_rejected(self):
        for value in (True, False, 1.5, [], {}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                audit([{"firm": value, "year": 2020}])

    def test_invalid_configuration_is_rejected_even_for_empty_data(self):
        cases = [
            {"entity": "firm", "period": "firm"},
            {"entity": "", "period": "year"},
            {"entity": "firm", "period": " "},
            {"entity": "firm", "period": "year", "value_columns": [""]},
            {"entity": "firm", "period": "year", "numeric_columns": [" "]},
            {"entity": "firm", "period": "year", "sample_limit": -1},
            {"entity": "firm", "period": "year", "sample_limit": True},
            {"entity": "firm", "period": "year", "sample_limit": 1.5},
            {"entity": "firm", "period": "year", "expected_periods": []},
            {"entity": "firm", "period": "year", "expected_periods": [2020, 2020]},
            {"entity": "firm", "period": "year", "expected_periods": [True]},
            {"entity": "firm", "period": "year", "expected_periods": [2020.0]},
            {"entity": "firm", "period": "year", "expected_periods": ["2020"]},
        ]
        for kwargs in cases:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                audit_rows([], **kwargs)


if __name__ == "__main__":
    unittest.main()
