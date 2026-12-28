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

    # add some associations; view_user() returns their rows and banks as data
    def test_add_associations_view_data(self):
        b.add_bank(conn, bank="root", shares=1)
        b.add_bank(conn, bank="A", shares=1, parent_bank="root")
        u.add_user(conn, username="user1", bank="A")

        self.assertEqual(
            u.view_user(conn, user="user1", cols=["username", "bank"], list_banks=True),
            {"columns": ["username", "bank"], "rows": [["user1", "A"]], "banks": ["A"]},
        )

    def test_default_columns_association_table(self):
        cur.execute("PRAGMA table_info (association_table)")
        columns = cur.fetchall()
        association_table = [column[1] for column in columns]

        self.assertEqual(schema.ASSOCIATION_TABLE, association_table)

    def test_view_association_noexist(self):
        with self.assertRaises(ValueError):
            u.view_user(conn, user="foo")

    # test JSON output for viewing an association
    def test_view_association(self):
        expected = textwrap.dedent("""\
        [
          {
            "active": 1,
            "username": "user1",
            "bank": "A",
            "shares": 1
          }
        ]
        """)
        test = fmt.render_view_rows(
            u.view_user(
                conn, user="user1", cols=["active", "username", "bank", "shares"]
            )
        )
        self.assertEqual(expected.strip(), test.strip())

    def test_view_association_table(self):
        expected = textwrap.dedent("""\
        active | username | bank | shares
        -------+----------+------+-------
        true   | user1    | A    | 1  
        """)
        test = fmt.render_view_rows(
            u.view_user(
                conn, user="user1", cols=["active", "username", "bank", "shares"]
            ),
            parsable=True,
        )
        self.assertEqual(expected.strip(), test.strip())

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
