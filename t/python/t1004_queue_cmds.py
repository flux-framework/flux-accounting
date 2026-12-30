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
import time

from fluxacct.database import create as c
from fluxacct.entities import queues as q


class TestAccountingCLI(unittest.TestCase):
    @classmethod
    def setUpClass(self):
        # create test accounting database
        self.dbname = f"TestDB_{os.path.basename(__file__)[:5]}_{round(time.time())}.db"
        c.create_db(self.dbname)
        global acct_conn
        global cur

        acct_conn = sqlite3.connect(self.dbname, timeout=60)
        acct_conn.row_factory = sqlite3.Row
        cur = acct_conn.cursor()

    # add a valid queue to queue_table
    def test_01_add_valid_queue(self):
        q.add_queue(acct_conn, queue="queue_1")
        cur.execute("SELECT * FROM queue_table WHERE queue='queue_1'")
        rows = cur.fetchall()

        self.assertEqual(len(rows), 1)

    # let's make sure if we try to add it a second time,
    # it fails gracefully
    def test_02_add_dup_queue(self):
        with self.assertRaises(sqlite3.IntegrityError):
            q.add_queue(acct_conn, queue="queue_1")

    # edit a value for a queue in the queue_table
    def test_03_edit_queue_successfully(self):
        q.edit_queue(acct_conn, queue="queue_1", max_running_jobs=50)
        cur.execute("SELECT max_running_jobs FROM queue_table WHERE queue='queue_1'")

        self.assertEqual(cur.fetchone()[0], 50)

    # edit multiple fields for a given queue
    def test_04_edit_multiple_fields(self):
        q.edit_queue(
            acct_conn,
            queue="queue_1",
            priority=1,
            max_running_jobs=128,
            max_sched_nodes_per_assoc=1234,
        )
        cur.execute(
            "SELECT priority, max_running_jobs, max_sched_nodes_per_assoc "
            "FROM queue_table WHERE queue='queue_1'"
        )
        results = cur.fetchall()

        self.assertEqual(results[0][0], 1)
        self.assertEqual(results[0][1], 128)
        self.assertEqual(results[0][2], 1234)

    # edit a value with a bad type for a queue in the queue_table
    def test_05_edit_queue_bad_type(self):
        with self.assertRaises(ValueError):
            q.edit_queue(acct_conn, queue="queue_1", max_running_jobs="foo")

    # reset a value for a queue in the queue_table
    def test_06_reset_queue_limit(self):
        q.edit_queue(acct_conn, queue="queue_1", max_running_jobs=-1)
        cur.execute("SELECT max_running_jobs FROM queue_table where queue='queue_1'")

        self.assertEqual(cur.fetchone()[0], 100)

    # remove a queue currently in the queue_table
    def test_07_delete_queue(self):
        q.delete_queue(acct_conn, queue="queue_1")
        cur.execute("SELECT * FROM queue_table WHERE queue='queue_1'")
        rows = cur.fetchall()

        self.assertEqual(len(rows), 0)

    # trying to view a queue that does not exist should raise a ValueError
    def test_08_view_queue_nonexistent(self):
        with self.assertRaises(ValueError):
            q.view_queue(acct_conn, "foo")

    # an empty queue_table is not an error for list_queues
    def test_09_list_queues_empty(self):
        self.assertEqual(
            q.list_queues(acct_conn, cols=["queue", "priority"]),
            {"columns": ["queue", "priority"], "rows": []},
        )

    # view_queue and list_queues return the queue's row as data
    def test_10_view_and_list_queue(self):
        q.add_queue(acct_conn, queue="queue_2", priority=5)
        expected = {"columns": ["queue", "priority"], "rows": [["queue_2", 5]]}
        self.assertEqual(q.list_queues(acct_conn, cols=["queue", "priority"]), expected)
        result = q.view_queue(acct_conn, "queue_2")
        self.assertEqual(result["columns"][:2], expected["columns"])
        self.assertEqual(result["rows"][0][:2], expected["rows"][0])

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
