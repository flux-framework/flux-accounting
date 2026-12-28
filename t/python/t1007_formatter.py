#!/usr/bin/env python3

###############################################################
# Copyright 2024 Lawrence Livermore National Security, LLC
# (c.f. AUTHORS, NOTICE.LLNS, COPYING)
#
# This file is part of the Flux resource manager framework.
# For details, see https://github.com/flux-framework.
#
# SPDX-License-Identifier: LGPL-3.0
###############################################################
import json
import unittest
import os
import sqlite3
import time

from fluxacct.database import create as c
from fluxacct.database import schema
from fluxacct.database import sql
from fluxacct.entities import banks as b
from fluxacct.formatting import formatters as fmt
from fluxacct.formatting import visuals as vis
from fluxacct.util import INTEGER_MAX

# rows as returned by the flux-accounting service
RESULT = {
    "columns": ["username", "active", "max_nodes"],
    "rows": [["u1", 1, INTEGER_MAX], ["u2", 0, 5]],
}

# job records as returned by the flux-accounting service
JOB = {
    "userid": 50001,
    "username": "u1",
    "jobid": 1,
    "t_submit": 0.0,
    "t_run": 1.0,
    "t_inactive": 11.0,
    "nnodes": 1,
    "ncores": 2,
    "ngpus": 0,
    "project": "",
    "bank": "A",
    "requested_duration": 60.0,
    "actual_duration": 10.0,
}
JOBS = {"jobs": [JOB, {**JOB, "jobid": 2, "bank": "very_long_bank_name"}]}

# bank-info nodes as returned by the flux-accounting service, which sends
# nan and inf as strings
BANK_INFO_NODE = {
    "shortname": "root",
    "depth": 0,
    "isuser": False,
    "shares": 1,
    "nshares": 1.0,
    "usage": 0.0,
    "nusage": 1.0,
    "fshare": "inf",
}
BANK_INFO = {
    "default_bank": "A",
    "nodes": [
        BANK_INFO_NODE,
        {
            **BANK_INFO_NODE,
            "shortname": "A",
            "depth": 1,
            "nusage": 0.0,
            "fshare": "nan",
        },
        {
            **BANK_INFO_NODE,
            "shortname": "u1",
            "depth": 1,
            "isuser": True,
            "fshare": 0.5,
        },
    ],
}


class TestAccountingCLI(unittest.TestCase):
    @classmethod
    def setUpClass(self):
        # create test accounting database
        self.dbname = f"TestDB_{os.path.basename(__file__)[:5]}_{round(time.time())}.db"
        c.create_db(self.dbname)
        global conn
        global cur

        conn = sqlite3.connect(self.dbname, timeout=60)
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()

    # initialize Formatter object with no data in Cursor object
    def test_AccountingFormatter_empty(self):
        with self.assertRaises(ValueError):
            cur.execute("SELECT * FROM bank_table")
            formatter = fmt.AccountingFormatter.from_cursor(cur)

    # add some data to a table and re-initialize formatter
    def test_AccountingFormatter_with_banks(self):
        b.add_bank(conn, bank="root", shares=1)
        b.add_bank(conn, bank="A", shares=1, parent_bank="root")
        b.add_bank(conn, bank="B", shares=1, parent_bank="root")
        b.add_bank(conn, bank="C", shares=1, parent_bank="root")

        cur.execute("SELECT * FROM bank_table")
        formatter = fmt.AccountingFormatter.from_cursor(cur)

        self.assertIsInstance(formatter, fmt.AccountingFormatter)

    # ensure formatter has the correct number of rows
    def test_formatter_get_rows(self):
        cur.execute("SELECT * FROM bank_table")
        formatter = fmt.AccountingFormatter.from_cursor(cur)

        self.assertEqual(len(formatter.get_rows()), 4)

    # ensure formatter retrieves only the column names passed by query
    def test_formatter_get_column_names_default(self):
        cur.execute("SELECT * FROM bank_table")
        formatter = fmt.AccountingFormatter.from_cursor(cur)

        self.assertEqual(formatter.get_column_names(), schema.BANK_TABLE)

    def test_formatter_get_column_names_custom(self):
        cur.execute("SELECT bank_id FROM bank_table")
        formatter = fmt.AccountingFormatter.from_cursor(cur)

        self.assertEqual(formatter.get_column_names(), ["bank_id"])

    # ensure default fields can be accessed for relevant flux-accounting
    # tables in DB
    def test_default_columns_association_table(self):
        cur.execute("PRAGMA table_info (association_table)")
        columns = cur.fetchall()
        association_table = [column[1] for column in columns]

        self.assertEqual(schema.ASSOCIATION_TABLE, association_table)

    def test_default_columns_bank_table(self):
        cur.execute("PRAGMA table_info (bank_table)")
        columns = cur.fetchall()
        bank_table = [column[1] for column in columns]

        self.assertEqual(schema.BANK_TABLE, bank_table)

    def test_default_columns_queue_table(self):
        cur.execute("PRAGMA table_info (queue_table)")
        columns = cur.fetchall()
        queue_table = [column[1] for column in columns]

        self.assertEqual(schema.QUEUE_TABLE, queue_table)

    def test_default_columns_project_table(self):
        cur.execute("PRAGMA table_info (project_table)")
        columns = cur.fetchall()
        project_table = [column[1] for column in columns]

        self.assertEqual(schema.PROJECT_TABLE, project_table)

    def test_default_columns_project_usage_state_table(self):
        cur.execute("PRAGMA table_info (project_usage_state)")
        columns = cur.fetchall()
        project_usage_state_table = [column[1] for column in columns]

        self.assertEqual(
            schema.PROJECT_USAGE_STATE_TABLE,
            project_usage_state_table,
        )

    def test_default_columns_jobs_table(self):
        cur.execute("PRAGMA table_info (jobs)")
        columns = cur.fetchall()
        jobs_table = [column[1] for column in columns]

        self.assertEqual(schema.JOBS_TABLE, jobs_table)

    # an exception is raised if the columns passed in are not valid
    def test_validate_columns_invalid(self):
        with self.assertRaises(ValueError):
            sql.validate_columns(["foo"], schema.ASSOCIATION_TABLE)

    def test_validate_columns_valid(self):
        cur.execute("SELECT username, bank FROM association_table")
        column_names = [description[0] for description in cur.description]

        sql.validate_columns(column_names, schema.ASSOCIATION_TABLE)

    # query_result() returns the columns and rows of a query as plain lists
    def test_query_result(self):
        cur.execute("SELECT bank, shares FROM bank_table WHERE bank='A'")
        self.assertEqual(
            sql.query_result(cur), {"columns": ["bank", "shares"], "rows": [["A", 1]]}
        )

    # the default table maps "active" to true/false and INTEGER_MAX to
    # "unlimited"
    def test_render_rows_table(self):
        expected = (
            "username | active | max_nodes\n"
            "---------+--------+----------\n"
            "u1       | true   | unlimited\n"
            "u2       | false  | 5        "
        )
        self.assertEqual(fmt.render_rows(RESULT), expected)

    # JSON maps INTEGER_MAX to "unlimited" but leaves "active" alone
    def test_render_rows_json(self):
        self.assertEqual(
            json.loads(fmt.render_rows(RESULT, json_fmt=True)),
            [
                {"username": "u1", "active": 1, "max_nodes": "unlimited"},
                {"username": "u2", "active": 0, "max_nodes": 5},
            ],
        )

    # a format string takes precedence and uses the raw values
    def test_render_rows_format_string(self):
        self.assertEqual(
            fmt.render_rows(
                RESULT, json_fmt=True, format_string="{username}|{max_nodes}"
            ),
            f"username|max_nodes\nu1|{INTEGER_MAX}\nu2|5",
        )

    def test_render_rows_format_string_bad_column(self):
        with self.assertRaisesRegex(ValueError, "Invalid column name"):
            fmt.render_rows(RESULT, format_string="{foo}")

    # an empty list prints only the header
    def test_render_rows_empty(self):
        empty = {"columns": ["queue", "priority"], "rows": []}
        self.assertEqual(fmt.render_rows(empty), "queue | priority\n------+---------\n")
        self.assertEqual(fmt.render_rows(empty, json_fmt=True), "[]")
        self.assertEqual(fmt.render_rows(empty, format_string="{queue}"), "queue")

    # view-* commands print JSON by default and a table with --parsable
    def test_render_view_rows(self):
        self.assertEqual(
            fmt.render_view_rows(RESULT), fmt.render_rows(RESULT, json_fmt=True)
        )
        self.assertEqual(
            fmt.render_view_rows(RESULT, parsable=True), fmt.render_rows(RESULT)
        )

    # --list-banks prints one bank per line unless a format string is passed
    def test_render_view_user_list_banks(self):
        result = {**RESULT, "banks": ["A", "B"]}
        self.assertEqual(fmt.render_view_user(result, list_banks=True), "A\nB\n")
        self.assertEqual(
            fmt.render_view_user(result, list_banks=True, format_string="{username}"),
            "username\nu1\nu2",
        )

    # the default job records table sizes each column to fit its values and
    # uses the username sent by the service
    def test_render_job_records_default(self):
        lines = fmt.render_job_records(JOBS).splitlines()
        self.assertEqual(len(lines), 3)
        self.assertIn("| bank                |", lines[0])
        self.assertIn("| A                   |", lines[1])
        self.assertIn("| very_long_bank_name |", lines[2])
        self.assertIn(f"| {'u1':<8} |", lines[1])
        self.assertTrue(lines[1].rstrip().endswith("| 50.00"))

    def test_render_job_records_format_string(self):
        self.assertEqual(
            fmt.render_job_records(JOBS, "{jobid.dec}|{username}|{bank}"),
            "jobid.dec|username|bank\n1|u1|A\n2|u1|very_long_bank_name\n",
        )

    # "resources" is only sent when the format string uses it
    def test_render_job_records_resources(self):
        result = {"jobs": [{**JOB, "resources": "R"}]}
        self.assertEqual(
            fmt.render_job_records(result, "{resources}"), "resources\nR\n"
        )

    def test_render_job_records_unknown_field(self):
        with self.assertRaisesRegex(ValueError, "Unknown format field: jobid.foo"):
            fmt.render_job_records(JOBS, "{jobid.foo}")

    # no job records prints only the header
    def test_render_job_records_empty(self):
        self.assertEqual(
            fmt.render_job_records({"jobs": []}, "{jobid}|{bank}"), "jobid|bank\n"
        )

    # bank-info marks the default bank with "*", indents users one more
    # space, and prints a nan fairshare as "--"
    def test_render_bank_info_parsable(self):
        self.assertEqual(
            fmt.render_bank_info(BANK_INFO, parsable=True),
            "Name|Shares|Norm_Shares|Norm_Usage|Norm_FS\n"
            "root|1|1.000000|1.000000|inf\n"
            " A*|1|1.000000|0.000000|--\n"
            "  u1|1|1.000000|1.000000|0.500",
        )

    def test_render_bank_info_noheader(self):
        self.assertEqual(
            fmt.render_bank_info(BANK_INFO, parsable=True, noheader=True),
            fmt.render_bank_info(BANK_INFO, parsable=True).split("\n", 1)[1],
        )

    def test_render_bank_info_verbose(self):
        lines = fmt.render_bank_info(BANK_INFO, verbose=True).splitlines()
        self.assertTrue(lines[0].endswith("Type"))
        self.assertTrue(lines[2].endswith("--  Bank"))
        self.assertTrue(lines[3].endswith("0.500  User"))

    # the service sends usage in node-seconds; the client divides by the
    # time unit
    def test_render_usage_report_time_units(self):
        report = {
            "report_type": "byuser",
            "sizebins": [0],
            "rows": [{"key": "u1", "values": [7200.0]}],
            "total": [7200.0],
        }
        for tunit, header, value in (
            (None, "user(nodesec)", "7200.00"),
            ("min", "user(nodemin)", "120.00"),
            ("hour", "user(nodehour)", "2.00"),
        ):
            with self.subTest(tunit=tunit):
                self.assertEqual(
                    fmt.render_usage_report({**report, "time_unit": tunit}),
                    f"{header:<26}        total\n"
                    f"{'u1':<24} {value:>14}\n"
                    f"{'TOTAL':<24} {value:>14}\n",
                )

    def test_render_usage_report_sizebins(self):
        report = {
            "report_type": None,
            "time_unit": None,
            "sizebins": [0, 2],
            "rows": [{"key": "A:u1", "values": [1.0, 2.0]}],
            "total": [1.0, 2.0],
        }
        self.assertEqual(
            fmt.render_usage_report(report),
            f"{'association(nodesec)':<24} {0:>13}+ {2:>13}+\n"
            f"{'A:u1':<24} {'1.00':>14} {'2.00':>14}\n"
            f"{'TOTAL':<24} {'1.00':>14} {'2.00':>14}\n",
        )

    # a report with no jobs prints the header and a TOTAL line
    def test_render_usage_report_empty(self):
        report = {
            "report_type": "bybank",
            "time_unit": None,
            "sizebins": [0],
            "rows": [],
            "total": [0],
        }
        self.assertEqual(
            fmt.render_usage_report(report),
            f"{'bank(nodesec)':<26}        total\n{'TOTAL':<24} {'0.00':>14}\n",
        )

    # show-usage labels each bar by association or bank and draws bars in
    # proportion to job_usage
    def test_render_show_usage(self):
        assoc = {
            "columns": ["username", "bank", "job_usage"],
            "rows": [["u1", "A", 10.0], ["u22", "B", 5.0]],
        }
        lines = vis.render_show_usage(assoc, "associations").splitlines()
        self.assertTrue(lines[0].startswith("u1 / A  | "))
        self.assertTrue(lines[1].startswith("u22 / B | "))
        self.assertTrue(lines[0].endswith(" 10.00"))
        bar_len = [len(line.split("|")[1].strip().split()[0]) for line in lines]
        self.assertGreater(bar_len[0], bar_len[1])
        self.assertGreater(bar_len[1], 0)

        banks = {"columns": ["bank", "job_usage"], "rows": [["A", 0.0]]}
        self.assertEqual(
            vis.render_show_usage(banks, "banks").split("|")[0].strip(), "A"
        )

    def test_render_show_usage_empty(self):
        empty = {"columns": ["bank", "job_usage"], "rows": []}
        self.assertEqual(vis.render_show_usage(empty, "banks"), "no data to display")

    # remove database and log file
    @classmethod
    def tearDownClass(self):
        conn.close()
        os.remove(self.dbname)


def suite():
    suite = unittest.TestSuite()

    return suite


if __name__ == "__main__":
    from pycotap import TAPTestRunner

    unittest.main(testRunner=TAPTestRunner())
