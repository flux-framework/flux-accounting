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
import unittest
import os
import sqlite3
import textwrap
import time

from fluxacct.database import create as c
from fluxacct.database import schema
from fluxacct.database import sql
from fluxacct.entities import associations as u
from fluxacct.entities import banks as b
from fluxacct.formatting import formatters as fmt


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

    # add some banks, initialize formatter
    def test_AccountingFormatter_with_banks(self):
        b.add_bank(conn, bank="root", shares=1)
        b.add_bank(conn, bank="A", shares=1, parent_bank="root")

        cur.execute("SELECT * FROM bank_table")
        result = sql.query_result(cur)
        formatter = fmt.AccountingFormatter(result["columns"], result["rows"])

        self.assertIsInstance(formatter, fmt.AccountingFormatter)

    def test_default_columns_bank_table(self):
        cur.execute("PRAGMA table_info (bank_table)")
        columns = cur.fetchall()
        bank_table = [column[1] for column in columns]

        self.assertEqual(schema.BANK_TABLE, bank_table)

    # test JSON output for listing all banks
    def test_list_banks_default(self):
        expected = textwrap.dedent("""\
        [
          {
            "bank_id": 1,
            "bank": "root",
            "active": 1,
            "parent_bank": "",
            "shares": 1,
            "job_usage": 0.0,
            "priority": 0.0,
            "ignore_older_than": 0
          },
          {
            "bank_id": 2,
            "bank": "A",
            "active": 1,
            "parent_bank": "root",
            "shares": 1,
            "job_usage": 0.0,
            "priority": 0.0,
            "ignore_older_than": 0
          }
        ]
        """)
        test = fmt.render_rows(b.list_banks(conn), json_fmt=True)
        self.assertEqual(expected.strip(), test.strip())

    # test JSON output with custom columns
    def test_list_banks_custom_one(self):
        expected = textwrap.dedent("""\
        [
          {
            "bank_id": 1
          },
          {
            "bank_id": 2
          }
        ]
        """)
        test = fmt.render_rows(b.list_banks(conn, cols=["bank_id"]), json_fmt=True)
        self.assertEqual(expected.strip(), test.strip())

    def test_list_banks_custom_two(self):
        expected = textwrap.dedent("""\
        [
          {
            "bank_id": 1,
            "bank": "root"
          },
          {
            "bank_id": 2,
            "bank": "A"
          }
        ]
        """)
        test = fmt.render_rows(
            b.list_banks(conn, cols=["bank_id", "bank"]), json_fmt=True
        )
        self.assertEqual(expected.strip(), test.strip())

    def test_list_banks_custom_three(self):
        expected = textwrap.dedent("""\
        [
          {
            "bank_id": 1,
            "bank": "root",
            "active": 1
          },
          {
            "bank_id": 2,
            "bank": "A",
            "active": 1
          }
        ]
        """)
        test = fmt.render_rows(
            b.list_banks(conn, cols=["bank_id", "bank", "active"]), json_fmt=True
        )
        self.assertEqual(expected.strip(), test.strip())

    def test_list_banks_custom_four(self):
        expected = textwrap.dedent("""\
        [
          {
            "bank_id": 1,
            "bank": "root",
            "active": 1,
            "parent_bank": ""
          },
          {
            "bank_id": 2,
            "bank": "A",
            "active": 1,
            "parent_bank": "root"
          }
        ]
        """)
        test = fmt.render_rows(
            b.list_banks(conn, cols=["bank_id", "bank", "active", "parent_bank"]),
            json_fmt=True,
        )
        self.assertEqual(expected.strip(), test.strip())

    def test_list_banks_custom_five(self):
        expected = textwrap.dedent("""\
        [
          {
            "bank_id": 1,
            "bank": "root",
            "active": 1,
            "parent_bank": "",
            "shares": 1
          },
          {
            "bank_id": 2,
            "bank": "A",
            "active": 1,
            "parent_bank": "root",
            "shares": 1
          }
        ]
        """)
        test = fmt.render_rows(
            b.list_banks(
                conn,
                cols=["bank_id", "bank", "active", "parent_bank", "shares"],
            ),
            json_fmt=True,
        )
        self.assertEqual(expected.strip(), test.strip())

    def test_list_banks_custom_six(self):
        expected = textwrap.dedent("""\
        [
          {
            "bank_id": 1,
            "bank": "root",
            "active": 1,
            "parent_bank": "",
            "shares": 1,
            "job_usage": 0.0
          },
          {
            "bank_id": 2,
            "bank": "A",
            "active": 1,
            "parent_bank": "root",
            "shares": 1,
            "job_usage": 0.0
          }
        ]
        """)
        test = fmt.render_rows(
            b.list_banks(
                conn,
                cols=[
                    "bank_id",
                    "bank",
                    "active",
                    "parent_bank",
                    "shares",
                    "job_usage",
                ],
            ),
            json_fmt=True,
        )
        self.assertEqual(expected.strip(), test.strip())

    def test_list_banks_table_default(self):
        expected = textwrap.dedent("""\
        bank_id | bank | active | parent_bank | shares | job_usage | priority | ignore_older_than
        --------+------+--------+-------------+--------+-----------+----------+------------------
        1       | root | true   |             | 1      | 0.0       | 0.0      | 0                
        2       | A    | true   | root        | 1      | 0.0       | 0.0      | 0      
        """)
        test = fmt.render_rows(b.list_banks(conn))
        self.assertEqual(expected.strip(), test.strip())

    def test_list_banks_table_custom_one(self):
        expected = textwrap.dedent("""\
        bank_id
        -------
        1      
        2            
        """)
        test = fmt.render_rows(b.list_banks(conn, cols=["bank_id"]))
        self.assertEqual(expected.strip(), test.strip())

    def test_list_banks_table_custom_two(self):
        expected = textwrap.dedent("""\
        bank_id | bank
        --------+-----
        1       | root
        2       | A      
        """)
        test = fmt.render_rows(b.list_banks(conn, cols=["bank_id", "bank"]))
        self.assertEqual(expected.strip(), test.strip())

    def test_list_banks_table_custom_three(self):
        expected = textwrap.dedent("""\
        bank_id | bank | active
        --------+------+-------
        1       | root | true  
        2       | A    | true     
        """)
        test = fmt.render_rows(b.list_banks(conn, cols=["bank_id", "bank", "active"]))
        self.assertEqual(expected.strip(), test.strip())

    def test_list_banks_table_custom_four(self):
        expected = textwrap.dedent("""\
        bank_id | bank | active | parent_bank
        --------+------+--------+------------
        1       | root | true   |            
        2       | A    | true   | root
        """)
        test = fmt.render_rows(
            b.list_banks(conn, cols=["bank_id", "bank", "active", "parent_bank"])
        )
        self.assertEqual(expected.strip(), test.strip())

    def test_list_banks_table_custom_five(self):
        expected = textwrap.dedent("""\
        bank_id | bank | active | parent_bank | shares
        --------+------+--------+-------------+-------
        1       | root | true   |             | 1     
        2       | A    | true   | root        | 1
        """)
        test = fmt.render_rows(
            b.list_banks(
                conn,
                cols=["bank_id", "bank", "active", "parent_bank", "shares"],
            )
        )
        self.assertEqual(expected.strip(), test.strip())

    def test_list_banks_table_custom_five(self):
        expected = textwrap.dedent("""\
        bank_id | bank | active | parent_bank | shares | job_usage
        --------+------+--------+-------------+--------+----------
        1       | root | true   |             | 1      | 0.0      
        2       | A    | true   | root        | 1      | 0.0
        """)
        test = fmt.render_rows(
            b.list_banks(
                conn,
                cols=[
                    "bank_id",
                    "bank",
                    "active",
                    "parent_bank",
                    "shares",
                    "job_usage",
                ],
            )
        )
        self.assertEqual(expected.strip(), test.strip())

    # view_bank() returns the sub-banks and associations under a bank in the
    # order they are displayed
    def test_view_bank_data(self):
        u.add_user(conn, username="user1", bank="A")
        result = b.view_bank(conn, bank="root", tree=True, users=True)
        self.assertEqual(result["columns"], schema.BANK_TABLE)
        self.assertEqual(result["rows"][0][1], "root")
        self.assertEqual(
            result["tree"],
            [
                {
                    "type": "bank",
                    "depth": 0,
                    "bank": "A",
                    "active": 1,
                    "shares": 1,
                    "job_usage": 0.0,
                },
                {
                    "type": "user",
                    "depth": 1,
                    "bank": "A",
                    "username": "user1",
                    "shares": 1,
                    "job_usage": 0.0,
                    "fairshare": 0.5,
                    "active": 1,
                },
            ],
        )
        self.assertEqual(result["users"]["rows"], [])

    def test_view_bank_render_tree(self):
        expected = textwrap.dedent("""\
        Bank                            Username              Active           RawShares            RawUsage           Fairshare
        root                                                    true                   1                 0.0
         A                                                      true                   1                 0.0
          A                                user1                true                   1                 0.0                 0.5
        """)
        test = fmt.render_view_bank(
            b.view_bank(conn, bank="root", tree=True), "root", tree=True
        )
        self.assertEqual(expected, test)

    def test_view_bank_render_parsable_tree(self):
        expected = textwrap.dedent("""\
        Bank|Username|Active|RawShares|RawUsage|Fairshare
        root||true|1|0.0
         A||true|1|0.0
          A|user1|true|1|0.0|0.5
        """)
        test = fmt.render_view_bank(
            b.view_bank(conn, bank="root", tree=True), "root", tree=True, parsable=True
        )
        self.assertEqual(expected, test)

    def test_view_bank_render_users(self):
        test = fmt.render_view_bank(
            b.view_bank(conn, bank="A", cols=["bank"], users=True), "A", users=True
        )
        self.assertEqual(
            test.split("\n\n")[0],
            fmt.render_rows(b.view_bank(conn, bank="A", cols=["bank"])),
        )
        self.assertIn("user1    | true   | A", test.split("\n\n")[1])

    def test_view_bank_render_no_users(self):
        test = fmt.render_view_bank(
            b.view_bank(conn, bank="root", users=True), "root", users=True
        )
        self.assertTrue(test.endswith("\n\nno users under root"))

    # without -t or -u, view-bank prints JSON unless a format string is passed
    def test_view_bank_render_default(self):
        result = b.view_bank(conn, bank="A")
        self.assertEqual(
            fmt.render_view_bank(result, "A"), fmt.render_rows(result, json_fmt=True)
        )
        self.assertEqual(
            fmt.render_view_bank(result, "A", tree=True, format_string="{bank}"),
            "bank\nA",
        )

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
