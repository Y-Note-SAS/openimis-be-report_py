"""Hardening around the two places client input reaches code or SQL.

* run_stored_proc_report writes procedure and parameter *names* into the SQL
  text. The report view passes every query-string key through as a kwarg, so
  a name is client input and must be refused unless it is a plain identifier.
* ReportService.process evaluates stored report definitions, which users can
  override. It must use the same restricted eval table as generate_report.
"""
from unittest import mock

from django.test import SimpleTestCase

from report import services


class RunStoredProcReportNamesTest(SimpleTestCase):
    def _run(self, proc, **params):
        cursor = mock.MagicMock()
        cursor.description = [("col",)]
        cursor.fetchall.return_value = [(1,)]
        connection = mock.MagicMock()
        connection.cursor.return_value.__enter__.return_value = cursor
        with mock.patch.object(services, "connection", connection):
            result = services.run_stored_proc_report(proc, **params)
        return cursor, result

    def test_plain_identifiers_are_run_with_bound_values(self):
        cursor, result = self._run("uspSSRSEnroledFamilies", LocationId="1; DROP TABLE x")
        sql, values = cursor.execute.call_args.args
        self.assertEqual(sql, "EXEC [uspSSRSEnroledFamilies] @LocationId = %s")
        # The value is still bound, never written into the SQL.
        self.assertEqual(values, ["1; DROP TABLE x"])
        self.assertEqual(result, [{"col": 1}])

    def test_parameter_name_with_sql_is_refused(self):
        for name in (
            "x = 1; DROP TABLE tblInsuree; --",
            "a b",
            "a]",
            "1abc",
            "",
            "a\n",
        ):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    self._run("uspSSRSEnroledFamilies", **{name: "1"})

    def test_procedure_name_with_sql_is_refused(self):
        for name in ("usp]; DROP TABLE x; --", "usp x", None):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    self._run(name)


class ReportServiceRestrictedEvalTest(SimpleTestCase):
    def test_process_uses_restricted_eval_table(self):
        definition = mock.Mock(definition='{"docElements": []}')
        with mock.patch.object(services.ReportDefinition, "objects") as objects, \
                mock.patch.object(services, "Report") as report_cls:
            objects.get.return_value = definition
            report_cls.return_value.errors = []
            report_cls.return_value.generate_pdf.return_value = b"%PDF"
            services.ReportService(user=None).process("some_report", {})
        self.assertIs(
            report_cls.call_args.kwargs.get("custom_functions"),
            services.RESTRICTED_REPORT_BRO_EVAL_TABLE,
        )
