#!/usr/bin/env python3

###############################################################
# Copyright 2020 Lawrence Livermore National Security, LLC
# (c.f. AUTHORS, NOTICE.LLNS, COPYING)
#
# This file is part of the Flux resource manager framework.
# For details, see https://github.com/flux-framework.
#
# SPDX-License-Identifier: LGPL-3.0
###############################################################
import unittest
import sys
import os
import time
import sqlite3
from datetime import datetime

from fluxacct.database import create as c
from fluxacct.entities import associations as a
from fluxacct.entities import banks as b


class TestAccountingCLI(unittest.TestCase):
    # create test flux-accounting database
    @classmethod
    def setUpClass(self):
        self.dbname = f"TestDB_{os.path.basename(__file__)[:5]}_{round(time.time())}.db"
        c.create_db(self.dbname)
        global acct_conn
        global cur
        try:
            acct_conn = sqlite3.connect(
                f"file:{self.dbname}?mode=rw", uri=True, timeout=60
            )
            acct_conn.row_factory = sqlite3.Row
            cur = acct_conn.cursor()
        except sqlite3.OperationalError:
            print(f"Unable to open test database file", file=sys.stderr)
            sys.exit(-1)

    # add a top-level account using add_bank()
    def test_01_add_bank_success(self):
        b.add_bank(acct_conn, bank="root", shares=100)
        cur.execute("SELECT * FROM bank_table WHERE bank='root'")
        rows = cur.fetchall()
        self.assertEqual(len(rows), 1)

    # a root bank already exists, so a ValueError will be raised
    def test_02_add_dup_bank(self):
        with self.assertRaises(ValueError):
            b.add_bank(acct_conn, bank="second_root", shares=100)

    # trying to add a sub account with an invalid parent bank
    # name should result in a ValueError
    def test_03_add_with_invalid_parent_bank(self):
        with self.assertRaises(ValueError):
            b.add_bank(
                acct_conn,
                bank="bad_subaccount",
                parent_bank="bad_parentaccount",
                shares=1,
            )

    # add a couple sub accounts whose parent is 'root'
    def test_04_add_sub_banks(self):
        b.add_bank(acct_conn, bank="sub_account_1", parent_bank="root", shares=50)
        cur.execute("SELECT * FROM bank_table WHERE bank='sub_account_1'")
        rows = cur.fetchall()
        self.assertEqual(len(rows), 1)
        b.add_bank(acct_conn, bank="sub_account_2", parent_bank="root", shares=50)
        cur.execute("SELECT * FROM bank_table WHERE bank='sub_account_2'")
        rows = cur.fetchall()
        self.assertEqual(len(rows), 1)

    # disable a bank currently in the bank_table
    def test_05_disable_bank_success(self):
        b.delete_bank(acct_conn, bank="sub_account_1")
        cur.execute("SELECT active FROM bank_table WHERE bank='sub_account_1'")
        rows = cur.fetchall()

        self.assertEqual(rows[0][0], 0)

    # disabling a parent bank should disable all of its sub banks
    def test_06_disable_parent_bank(self):
        b.add_bank(acct_conn, bank="B", parent_bank="root", shares=1)
        b.add_bank(acct_conn, bank="D", parent_bank="B", shares=1)
        b.add_bank(acct_conn, bank="E", parent_bank="B", shares=1)
        b.add_bank(acct_conn, bank="C", parent_bank="root", shares=1)
        b.add_bank(acct_conn, bank="F", parent_bank="C", shares=1)
        b.add_bank(acct_conn, bank="G", parent_bank="C", shares=1)

        b.delete_bank(acct_conn, bank="root")
        cur.execute("SELECT active FROM bank_table WHERE bank='root'")
        rows = cur.fetchall()
        self.assertEqual(rows[0][0], 0)

        cur.execute("SELECT active FROM bank_table WHERE bank='B'")
        rows = cur.fetchall()
        self.assertEqual(rows[0][0], 0)

        cur.execute("SELECT active FROM bank_table WHERE bank='F'")
        rows = cur.fetchall()
        self.assertEqual(rows[0][0], 0)

    # edit a bank value
    def test_07_edit_bank_value(self):
        b.edit_bank(acct_conn, bank="root", shares=50)
        cursor = acct_conn.cursor()
        cursor.execute("SELECT shares FROM bank_table where bank='root'")

        self.assertEqual(cursor.fetchone()[0], 50)

    def test_07a_edit_bank_human_readable_timestamp(self):
        b.edit_bank(
            acct_conn,
            bank="root",
            ignore_older_than="Jan 1, 1990 8am",
        )
        row = acct_conn.execute(
            "SELECT ignore_older_than, typeof(ignore_older_than) "
            "FROM bank_table WHERE bank='root'"
        ).fetchone()

        expected = int(datetime(1990, 1, 1, 8).timestamp())
        self.assertEqual(row[0], expected)
        self.assertEqual(row[1], "integer")

    def test_07b_edit_bank_numeric_timestamp_string(self):
        b.edit_bank(acct_conn, bank="root", ignore_older_than="631180801")
        row = acct_conn.execute(
            "SELECT ignore_older_than, typeof(ignore_older_than) "
            "FROM bank_table WHERE bank='root'"
        ).fetchone()

        self.assertEqual(row[0], 631180801)
        self.assertEqual(row[1], "integer")

    def test_07c_invalid_timestamp_does_not_edit_bank(self):
        with self.assertRaisesRegex(ValueError, "not a valid timestamp"):
            b.edit_bank(
                acct_conn,
                bank="root",
                shares=75,
                ignore_older_than="not-a-timestamp",
            )
        row = acct_conn.execute(
            "SELECT shares, ignore_older_than FROM bank_table WHERE bank='root'"
        ).fetchone()

        self.assertEqual(tuple(row), (50, 631180801))

    # edit a bank's parent bank
    def test_08_edit_parent_bank_success(self):
        b.add_bank(acct_conn, bank="A", parent_bank="root", shares=1)
        b.add_bank(acct_conn, bank="B", parent_bank="root", shares=1)

        # set bank's parent bank to A
        b.add_bank(acct_conn, bank="C", parent_bank="A", shares=1)

        # change bank's parent bank to B
        b.edit_bank(acct_conn, bank="C", parent_bank="B")

        cursor = acct_conn.cursor()
        cursor.execute("SELECT parent_bank FROM bank_table WHERE bank='C'")

        self.assertEqual(cursor.fetchone()[0], "B")

    # trying to edit a bank's parent bank to a bank that does not
    # exist should raise a ValueError
    def test_09_edit_parent_bank_failure(self):
        with self.assertRaises(ValueError):
            b.edit_bank(acct_conn, bank="C", parent_bank="foo")

    def test_09a_edit_parent_bank_with_associations(self):
        source = "reparent_source"
        destination = "reparent_destination"
        username = "reparent_user"
        b.add_bank(acct_conn, bank=source, parent_bank="root", shares=1)
        b.add_bank(acct_conn, bank=destination, parent_bank="root", shares=1)
        a.add_user(acct_conn, username=username, bank=destination, uid=5050)

        for active in (True, False):
            with self.subTest(active=active):
                if not active:
                    a.delete_user(acct_conn, username, destination)
                with self.assertRaisesRegex(ValueError, "currently has associations"):
                    b.edit_bank(
                        acct_conn, bank=source, parent_bank=destination, shares=99
                    )
                row = acct_conn.execute(
                    "SELECT parent_bank, shares FROM bank_table WHERE bank=?",
                    (source,),
                ).fetchone()
                self.assertEqual(tuple(row), ("root", 1))

    def test_09b_edit_parent_bank_within_subtree(self):
        bank = "cycle_bank"
        child = "cycle_child"
        grandchild = "cycle_grandchild"
        b.add_bank(acct_conn, bank=bank, parent_bank="root", shares=1)
        b.add_bank(acct_conn, bank=child, parent_bank=bank, shares=1)
        b.add_bank(acct_conn, bank=grandchild, parent_bank=child, shares=1)

        for parent_bank in (bank, child, grandchild):
            with self.subTest(parent_bank=parent_bank):
                with self.assertRaisesRegex(
                    ValueError, "cannot be moved under itself or one of its sub-banks"
                ):
                    b.edit_bank(
                        acct_conn, bank=bank, parent_bank=parent_bank, shares=99
                    )
                row = acct_conn.execute(
                    "SELECT parent_bank, shares FROM bank_table WHERE bank=?",
                    (bank,),
                ).fetchone()
                self.assertEqual(tuple(row), ("root", 1))

    # trying to edit a bank's shares <= 0 should raise
    # a ValueError
    def test_10_edit_bank_value_fail(self):
        with self.assertRaises(ValueError):
            b.add_bank(acct_conn, bank="bad_bank", shares=10)
            b.edit_bank(acct_conn, bank="bad_bank", shares=-1)

    # trying to view a bank that does not exist should raise a ValueError
    def test_11_view_bank_nonexistent(self):
        with self.assertRaises(ValueError):
            b.view_bank(acct_conn, bank="foo")

    # try to add a bank that is currently disabled and make sure that it
    # gets reactivated
    def test_12_reactivate_bank(self):
        # check that bank is disabled
        cur.execute("SELECT active FROM bank_table WHERE bank='G'")
        rows = cur.fetchall()
        self.assertEqual(rows[0][0], 0)

        # re-add bank
        b.add_bank(acct_conn, bank="G", parent_bank="C", shares=1)

        cur.execute("SELECT active FROM bank_table WHERE bank='G'")
        rows = cur.fetchall()
        self.assertEqual(rows[0][0], 1)

    # actually remove a bank row from the bank_table
    def test_13_delete_bank_force(self):
        b.delete_bank(acct_conn, bank="G", force=True)
        cur.execute("SELECT * FROM bank_table WHERE bank='G'")
        rows = cur.fetchall()
        self.assertEqual(len(rows), 0)

    # actually delete multiple banks from bank_table by deleting a parent bank
    def test_14_delete_parent_bank_force(self):
        b.delete_bank(acct_conn, bank="C", force=True)
        cur.execute("SELECT * FROM bank_table WHERE bank='C'")
        rows = cur.fetchall()
        self.assertEqual(len(rows), 0)
        cur.execute("SELECT * FROM bank_table WHERE parent_bank='C'")
        rows = cur.fetchall()
        self.assertEqual(len(rows), 0)

    # bank name cannot be named "DNE" because it is a reserved keyword
    def test_15_add_bank_cannot_use_DNE(self):
        with self.assertRaisesRegex(
            ValueError,
            '"DNE" is a reserved keyword in flux-accounting; '
            "please choose a different name",
        ):
            b.add_bank(acct_conn, bank="DNE", parent_bank="root", shares=1)

    # remove database and log file
    @classmethod
    def tearDownClass(self):
        acct_conn.close()
        os.remove(self.dbname)


def suite():
    suite = unittest.TestSuite()

    return suite


if __name__ == "__main__":
    from pycotap import TAPTestRunner

    unittest.main(testRunner=TAPTestRunner())
