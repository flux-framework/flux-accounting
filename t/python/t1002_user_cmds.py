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
import os
import sqlite3
import io
import time
import sys

from unittest import mock

from flux.constants import FLUX_USERID_UNKNOWN
from fluxacct.database import create as c
from fluxacct.entities import associations as u
from fluxacct.formatting import formatters as fmt
from fluxacct.entities import banks as b


class TestAccountingCLI(unittest.TestCase):
    # create accounting, job-archive databases
    @classmethod
    def setUpClass(self):
        # create example accounting database
        self.dbname = f"TestDB_{os.path.basename(__file__)[:5]}_{round(time.time())}.db"
        c.create_db(self.dbname)
        global acct_conn
        try:
            acct_conn = sqlite3.connect(
                f"file:{self.dbname}?mode=rw", uri=True, timeout=60
            )
            acct_conn.row_factory = sqlite3.Row
            cur = acct_conn.cursor()
        except sqlite3.OperationalError:
            print(f"Unable to open test database file", file=sys.stderr)
            sys.exit(-1)

    # add a valid user to association_table
    def test_01_add_valid_user(self):
        b.add_bank(acct_conn, bank="root", shares=10)
        b.add_bank(acct_conn, bank="A", parent_bank="root", shares=10)
        b.add_bank(acct_conn, bank="B", parent_bank="root", shares=10)
        u.add_user(
            acct_conn,
            username="fluxuser",
            uid="1234",
            bank="A",
            shares="10",
            queues="",
        )
        cursor = acct_conn.cursor()
        num_rows_assoc_table = cursor.execute("DELETE FROM association_table").rowcount
        num_rows_job_usage_factor_table = cursor.execute(
            "DELETE FROM job_usage_factor_table"
        ).rowcount

        self.assertEqual(num_rows_assoc_table, num_rows_job_usage_factor_table)

    # adding a user with the same primary key (username, bank) should
    # return an IntegrityError
    def test_02_add_duplicate_primary_key(self):
        with self.assertRaises(sqlite3.IntegrityError):
            u.add_user(
                acct_conn,
                username="fluxuser",
                uid="1234",
                bank="A",
                shares="10",
                queues="",
            )
            u.add_user(
                acct_conn,
                username="fluxuser",
                uid="1234",
                bank="A",
                shares="10",
                queues="",
            )

    # add a user with the same username but a different bank
    def test_03_add_duplicate_user(self):
        u.add_user(
            acct_conn,
            username="dup_user",
            uid="5678",
            bank="A",
            shares="10",
            queues="",
        )
        u.add_user(
            acct_conn,
            username="dup_user",
            uid="5678",
            bank="B",
            shares="10",
            queues="",
        )
        cursor = acct_conn.cursor()
        cursor.execute("SELECT * from association_table where username='dup_user'")
        num_rows = cursor.execute(
            "DELETE FROM association_table where username='dup_user'"
        ).rowcount

        self.assertEqual(num_rows, 2)

    # edit a value for a user in the association table
    def test_04_edit_user_value(self):
        u.edit_user(
            acct_conn,
            username="fluxuser",
            bank="A",
            shares=10000,
        )
        cursor = acct_conn.cursor()
        cursor.execute("SELECT shares FROM association_table where username='fluxuser'")

        self.assertEqual(cursor.fetchone()[0], 10000)

    # reset a value for a user in the association table by
    # passing -1
    def test_05_edit_reset_user_value(self):
        u.edit_user(
            acct_conn,
            username="fluxuser",
            bank="A",
            shares="-1",
        )
        cursor = acct_conn.cursor()
        cursor.execute("SELECT shares FROM association_table where username='fluxuser'")

        self.assertEqual(cursor.fetchone()[0], 1)

    # disable a user from the association table
    def test_06_delete_user(self):
        cursor = acct_conn.cursor()
        cursor.execute(
            "SELECT * FROM association_table WHERE username='fluxuser' AND bank='A'"
        )
        num_rows_before_delete = cursor.fetchall()

        self.assertEqual(len(num_rows_before_delete), 1)

        u.delete_user(acct_conn, username="fluxuser", bank="A")

        cursor.execute(
            "SELECT active FROM association_table WHERE username='fluxuser' AND bank='A'"
        )
        rows = cursor.fetchall()

        self.assertEqual(rows[0][0], 0)

    # check for a new user's default bank
    def test_07_check_default_bank_new_user(self):
        b.add_bank(acct_conn, bank="test_bank", parent_bank="root", shares=10)
        u.add_user(
            acct_conn,
            username="test_user1",
            uid="5000",
            bank="test_bank",
        )
        cursor = acct_conn.cursor()
        cursor.execute(
            "SELECT default_bank FROM association_table WHERE username='test_user1'"
        )

        self.assertEqual(cursor.fetchone()[0], "test_bank")

    # check for an existing user's default bank
    def test_08_check_default_bank_existing_user(self):
        b.add_bank(acct_conn, bank="other_test_bank", parent_bank="root", shares=10)
        u.add_user(
            acct_conn,
            username="test_user1",
            uid="5000",
            bank="other_test_bank",
        )
        cursor = acct_conn.cursor()
        cursor.execute(
            "SELECT default_bank FROM association_table WHERE username='test_user1'"
        )

        self.assertEqual(cursor.fetchone()[0], "test_bank")

    # check that we can successfully edit the default bank for a user
    def test_09_edit_default_bank(self):
        u.edit_user(
            acct_conn,
            username="test_user1",
            default_bank="other_test_bank",
        )
        cursor = acct_conn.cursor()
        cursor.execute(
            "SELECT default_bank FROM association_table WHERE username='test_user1'"
        )

        self.assertEqual(cursor.fetchone()[0], "other_test_bank")

    def test_10_view_nonexistent_user(self):
        with self.assertRaises(ValueError):
            u.view_user(acct_conn, "foo")

    # disable a user who belongs to multiple banks; make sure that the default_bank
    # is updated to the next earliest associated bank
    def test_11_disable_user_default_bank_row(self):
        b.add_bank(acct_conn, bank="C", parent_bank="root", shares=1)
        b.add_bank(acct_conn, bank="D", parent_bank="root", shares=1)
        u.add_user(acct_conn, username="test_user2", bank="C")
        u.add_user(acct_conn, username="test_user2", bank="D")
        cur = acct_conn.cursor()
        cur.execute(
            "SELECT default_bank FROM association_table WHERE username='test_user2'"
        )

        self.assertEqual(cur.fetchone()[0], "C")

        u.delete_user(acct_conn, username="test_user2", bank="C")
        cur.execute(
            "SELECT default_bank FROM association_table WHERE username='test_user2'"
        )

        self.assertEqual(cur.fetchone()[0], "D")

    # disable a user who only belongs to one bank; make sure that the default_bank
    # stays the same after disabling
    def test_12_disable_user_default_bank_row_2(self):
        u.add_user(acct_conn, username="test_user3", bank="A")
        cur = acct_conn.cursor()
        cur.execute(
            "SELECT default_bank FROM association_table WHERE username='test_user3'"
        )

        self.assertEqual(cur.fetchone()[0], "A")

        u.delete_user(acct_conn, username="test_user3", bank="A")

        cur.execute(
            "SELECT default_bank FROM association_table WHERE username='test_user3'"
        )

        self.assertEqual(cur.fetchone()[0], "A")

    # adding a user to a nonexistent bank should raise a ValueError
    def test_13_add_user_to_nonexistent_bank(self):
        with self.assertRaises(ValueError):
            u.add_user(acct_conn, username="test_user4", bank="foo")

    # edit a user's userid
    def test_14_edit_user_userid(self):
        cur = acct_conn.cursor()
        u.add_user(acct_conn, username="test_user5", bank="A")

        cur.execute("SELECT userid FROM association_table WHERE username='test_user5'")
        self.assertEqual(cur.fetchone()[0], FLUX_USERID_UNKNOWN)

        u.edit_user(acct_conn, username="test_user5", userid="12345")
        cur.execute("SELECT userid FROM association_table WHERE username='test_user5'")
        self.assertEqual(cur.fetchone()[0], 12345)

    # adding a user with a nonexistent queue should raise a ValueError
    def test_15_add_user_with_nonexistent_queue(self):
        with self.assertRaises(ValueError):
            u.add_user(acct_conn, username="test_user4", bank="A", queues="foo")

    # adding a user with a nonexistent project should raise a ValueError
    def test_15_add_user_with_nonexistent_project(self):
        with self.assertRaises(ValueError):
            u.add_user(acct_conn, username="test_user4", bank="A", projects="foo")

    # edit a user's fair-share value
    def test_16_edit_user_fairshare(self):
        cur = acct_conn.cursor()
        cur.execute(
            "SELECT fairshare FROM association_table WHERE username='test_user5'"
        )
        fairshare = cur.fetchall()
        self.assertEqual(fairshare[0][0], 0.5)

        u.edit_user(acct_conn, username="test_user5", fairshare=0.95)
        cur.execute(
            "SELECT fairshare FROM association_table WHERE username='test_user5'"
        )
        fairshare = cur.fetchall()
        self.assertEqual(fairshare[0][0], 0.95)

    # actually remove a user from the association_table
    def test_17_delete_user_force(self):
        cur = acct_conn.cursor()
        select_stmt = "SELECT * FROM association_table WHERE username='test_user5'"
        cur.execute(select_stmt)
        result = cur.fetchall()
        self.assertEqual(len(result), 1)

        # pass force=True to actually remove the user row from the table
        u.delete_user(acct_conn, username="test_user5", bank="A", force=True)
        cur.execute(select_stmt)
        result = cur.fetchall()
        self.assertEqual(len(result), 0)

    # actually remove a user from the association_table where their default
    # bank needs to be updated
    def test_18_delete_user_force_update_bank(self):
        cur = acct_conn.cursor()
        select_stmt = (
            "SELECT default_bank FROM association_table WHERE username='test_user6'"
        )
        # add two associations
        u.add_user(acct_conn, username="test_user6", bank="A")
        u.add_user(acct_conn, username="test_user6", bank="B")
        cur.execute(select_stmt)
        default_bank = cur.fetchall()
        self.assertEqual(default_bank[0][0], "A")

        # delete one of the rows with force=True
        u.delete_user(acct_conn, username="test_user6", bank="A", force=True)
        cur.execute(select_stmt)
        default_bank = cur.fetchall()
        self.assertEqual(default_bank[0][0], "B")

    # pass a bad kwarg to edit_all_users(); ensure a ValueError is raised
    def test_19_edit_all_users_bad_kwarg(self):
        with self.assertRaises(ValueError) as err:
            u.edit_all_users(acct_conn, foo="bar")

        self.assertIn("unrecognized argument(s) passed: ['foo']", str(err.exception))

    # set job_usage to True to get breakdown of job usage
    def test_20_view_user_job_usage_no_usage(self):
        result = fmt.render_view_rows(
            u.view_user(acct_conn, user="test_user1", job_usage=True)
        )

        self.assertIn("username", result)
        self.assertIn("bank", result)
        self.assertIn('"period": 0', result)
        self.assertIn('"period": 1', result)
        self.assertIn('"period": 2', result)
        self.assertIn('"period": 3', result)
        self.assertIn("test_user1", result)

    # edit the job usage columns and make suer they are populated in result
    def test_21_view_user_job_usage_usage(self):
        cur = acct_conn.cursor()
        cur.execute(
            "UPDATE job_usage_per_association_table SET value=1.23 "
            "WHERE username='test_user5' AND bank='A' AND period=0"
        )
        cur.execute(
            "UPDATE job_usage_per_association_table SET value=4.56 "
            "WHERE username='test_user5' AND bank='A' AND period=1"
        )
        acct_conn.commit()
        result = fmt.render_view_rows(
            u.view_user(acct_conn, user="test_user5", job_usage=True)
        )
        self.assertIn("1.23", result)
        self.assertIn("4.56", result)

    # make sure that when a new association is added, the job_usage_per_association_table
    # is also populated with the new association
    def test_22_add_user_check_job_usage_per_assoc_table(self):
        u.add_user(acct_conn, username="test_user7", bank="A")
        cur = acct_conn.cursor()
        result = cur.execute(
            "SELECT * FROM job_usage_per_association_table "
            "WHERE username='test_user7' AND bank='A'"
        ).fetchall()
        self.assertEqual(len(result), 4)

    # a failure during add_user should roll back *all* of its INSERT statements,
    # leaving no orphaned rows in the table
    def test_23_add_user_is_atomic_on_failure(self):
        cur = acct_conn.cursor()
        before = cur.execute(
            "SELECT COUNT(*) FROM job_usage_per_association_table"
        ).fetchone()[0]

        # force a failure partway through by pointing at a nonexistent bank,
        # which raises after the table has been validated but is caught as ValueError
        with self.assertRaises(ValueError):
            u.add_user(acct_conn, username="baduser", uid="9999", bank="dne")

        self.assertFalse(u.association_is_active(cur, "baduser", "dne"))
        after = cur.execute(
            "SELECT COUNT(*) FROM job_usage_per_association_table"
        ).fetchone()[0]
        self.assertEqual(before, after)
        self.assertFalse(acct_conn.in_transaction)

    # make sure creation_time and mod_time are equal for a new association
    def test_24_add_user_same_timestamp(self):
        cur = acct_conn.cursor()

        with mock.patch("time.time", side_effect=[1000.0, 2000.0]):
            u.add_user(acct_conn, username="user_timestamps", uid="9998", bank="A")

        creation_time, mod_time = cur.execute(
            "SELECT creation_time, mod_time FROM association_table "
            "WHERE username=? AND bank=?",
            ("user_timestamps", "A"),
        ).fetchone()

        self.assertEqual(creation_time, mod_time)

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
