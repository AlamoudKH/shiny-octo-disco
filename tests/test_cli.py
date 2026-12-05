"""End-to-end behavior for CSV validation, reports and process exit codes."""

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from panelaudit.cli import main


class CliTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.input = self.root / "input.csv"

    def run_audit(self, content="firm,year,revenue\nA,2020,100\n", *options):
        self.input.write_text(content, encoding="utf-8")
        output, error = io.StringIO(), io.StringIO()
        with redirect_stdout(output), redirect_stderr(error):
            code = main(
                [str(self.input), "--entity", "firm", "--period", "year", *options]
            )
        return code, output.getvalue(), error.getvalue()

    def test_json_clean_report_and_success_status(self):
        code, output, error = self.run_audit(
            "firm,year,revenue\nA,2020,100\n",
            "--numeric",
            "revenue",
            "--format",
            "json",
        )
        self.assertEqual(code, 0)
        self.assertEqual(error, "")
        self.assertEqual(json.loads(output)["issues"], [])

    def test_error_findings_preserve_json_and_failure_status(self):
        code, output, error = self.run_audit(
            "firm,year\nA,2020\nA,2020\n", "--format", "json"
        )
        self.assertEqual(code, 1)
        self.assertEqual(error, "")
        self.assertEqual(json.loads(output)["summary"]["duplicate_key_count"], 1)

    def test_warning_only_audit_and_strict_mode(self):
        content = "firm,year\nA,2020\nA,2022\n"
        self.assertEqual(self.run_audit(content)[0], 0)
        self.assertEqual(self.run_audit(content, "--strict")[0], 1)

    def test_expected_window_reports_unobserved_period(self):
        code, output, _ = self.run_audit(
            "firm,year\nA,2020\nA,2022\n",
            "--expected-periods",
            "2020:2022",
            "--format",
            "json",
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output)["summary"]["missing_combinations"], 1)

    def test_bom_and_quoted_multiline_record(self):
        code, output, _ = self.run_audit(
            '\ufefffirm,year\n"Firm\nname",2020\n', "--format", "json"
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output)["summary"]["row_count"], 1)

    def test_invalid_csv_shapes_and_headers_do_not_emit_partial_report(self):
        inputs = [
            "",
            "\n",
            "firm,year,firm\nA,2020,A\n",
            "firm, \nA,2020\n",
            "firm,year\nA\n",
            "firm,year\nA,2020,extra\n",
            'firm,year\n"unterminated,2020\n',
        ]
        for content in inputs:
            with self.subTest(content=content):
                code, output, error = self.run_audit(content, "--format", "json")
                self.assertEqual(code, 2)
                self.assertEqual(output, "")
                self.assertIn("panelaudit:", error)

    def test_header_only_missing_selected_column_is_input_error(self):
        code, output, _ = self.run_audit("firm,year\n", "--numeric", "absent")
        self.assertEqual(code, 2)
        self.assertEqual(output, "")

    def test_header_only_valid_dataset_has_empty_warning(self):
        code, output, _ = self.run_audit("firm,year\n", "--format", "json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output)["issues"][0]["code"], "empty_dataset")

    def test_atomic_report_file_without_stdout(self):
        target = self.root / "report.json"
        code, output, error = self.run_audit(
            "firm,year\nA,2020\n", "--format", "json", "--output", str(target)
        )
        self.assertEqual((code, output, error), (0, "", ""))
        self.assertTrue(json.loads(target.read_text())["summary"]["balanced"])

    def test_existing_report_survives_bad_input(self):
        target = self.root / "report.json"
        target.write_text("previous report")
        self.assertEqual(self.run_audit("bad\n", "--output", str(target))[0], 2)
        self.assertEqual(target.read_text(), "previous report")

    def test_output_cannot_replace_dataset_or_hardlink(self):
        content = "firm,year\nA,2020\n"
        self.assertEqual(self.run_audit(content, "--output", str(self.input))[0], 2)
        self.assertEqual(self.input.read_text(), content)
        link = self.root / "linked.csv"
        os.link(self.input, link)
        self.assertEqual(self.run_audit(content, "--output", str(link))[0], 2)
        self.assertEqual(self.input.read_text(), content)

    def test_missing_output_directory_is_io_error(self):
        code, output, error = self.run_audit(
            "firm,year\nA,2020\n",
            "--output",
            str(self.root / "missing" / "report.json"),
        )
        self.assertEqual(code, 2)
        self.assertEqual(output, "")
        self.assertIn("panelaudit:", error)

    def test_negative_sample_limit_is_input_error(self):
        self.assertEqual(
            self.run_audit("firm,year\nA,2020\n", "--sample-limit", "-1")[0], 2
        )

    def test_invalid_expected_ranges_are_usage_errors(self):
        for value in ("2022:2020", "2020", "2020:2020.5", "0:100000"):
            with self.subTest(value=value), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    main(
                        [
                            "-",
                            "--entity",
                            "firm",
                            "--period",
                            "year",
                            "--expected-periods",
                            value,
                        ]
                    )
                self.assertEqual(raised.exception.code, 2)

    def test_standard_input_and_utf8_failure(self):
        output = io.StringIO()
        with (
            patch("sys.stdin", io.StringIO("firm,year\nA,2020\n")),
            redirect_stdout(output),
        ):
            self.assertEqual(main(["-", "--entity", "firm", "--period", "year"]), 0)
        self.input.write_bytes(b"firm,year\n\xff,2020\n")
        with redirect_stderr(io.StringIO()):
            self.assertEqual(
                main([str(self.input), "--entity", "firm", "--period", "year"]), 2
            )

    def test_module_entry_point(self):
        process = subprocess.run(
            [sys.executable, "-m", "panelaudit", "--version"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(process.returncode, 0)
        self.assertEqual(process.stdout.strip(), "PanelAudit 0.1.0")

    def test_redirected_stdin_cannot_be_replaced_by_report(self):
        content = "firm,year\nA,2020\n"
        self.input.write_text(content)
        with self.input.open() as stream:
            process = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "panelaudit",
                    "-",
                    "--entity",
                    "firm",
                    "--period",
                    "year",
                    "--output",
                    str(self.input),
                ],
                stdin=stream,
                capture_output=True,
                text=True,
                check=False,
            )
        self.assertEqual(process.returncode, 2)
        self.assertEqual(self.input.read_text(), content)


if __name__ == "__main__":
    unittest.main()
