#!/usr/bin/env python3
###############################################################
# Copyright 2026 Lawrence Livermore National Security, LLC
# (c.f. AUTHORS, NOTICE.LLNS, COPYING)
#
# This file is part of the Flux resource manager framework.
# For details, see https://github.com/flux-framework.
#
# SPDX-License-Identifier: LGPL-3.0
###############################################################
"""
Helpers for testing that flux account-update-db repairs associations that are
missing job usage rows, e.g. associations imported with pop-db before it
initialized job_usage_factor_table and job_usage_per_association_table.

Usage:
    assoc_usage_repair.py setup <db> <periodic|continuous>
    assoc_usage_repair.py check <db> <periodic|continuous> <start_time>
    assoc_usage_repair.py snapshot <db>
    assoc_usage_repair.py add-job <db> <userid> <bank> [seconds]
"""

import json
import sqlite3
import sys
import time

from fluxacct.database import create as c
from fluxacct.entities import associations as u
from fluxacct.entities import banks as b

# (username, userid, job_usage) for associations inserted directly into
# association_table, without any usage rows
BROKEN_ASSOCIATIONS = [("fresh", 5001, 0.0), ("seeded", 5002, 400.0)]
NUM_PERIODS = 4


def setup(path, decay_method):
    c.create_db(path, decay_method=decay_method)
    conn = sqlite3.connect(path)
    b.add_bank(conn, bank="root", shares=1)
    b.add_bank(conn, parent_bank="root", bank="A", shares=1)

    # a healthy association whose existing usage rows must not change
    u.add_user(conn, username="kept", uid=5000, bank="A")
    conn.execute(
        "UPDATE job_usage_factor_table SET last_job_timestamp=123.0 "
        "WHERE username='kept'"
    )
    conn.execute(
        "UPDATE job_usage_per_association_table SET value=5.0 "
        "WHERE username='kept' AND period=1"
    )

    # associations added the way pop-db used to add them
    conn.executemany(
        """
        INSERT INTO association_table
            (creation_time, username, userid, bank, default_bank, job_usage)
        VALUES (0, ?, ?, 'A', 'A', ?)
        """,
        BROKEN_ASSOCIATIONS,
    )
    if decay_method == "periodic":
        conn.execute(
            "INSERT INTO association_table "
            "(creation_time, username, userid, bank, default_bank, job_usage) "
            "VALUES (0, 'partial', 5003, 'A', 'A', 400.0)"
        )
        conn.execute(
            "INSERT INTO job_usage_per_association_table "
            "(username, userid, bank, period, value) "
            "VALUES ('partial', 5003, 'A', 1, 100.0)"
        )
    conn.commit()
    conn.close()


def fetch(conn, query, username):
    return [tuple(row) for row in conn.execute(query, (username,)).fetchall()]


def check(path, decay_method, start_time):
    conn = sqlite3.connect(path)
    checkpoint_query = (
        "SELECT userid, last_job_timestamp FROM job_usage_factor_table "
        "WHERE username=? AND bank='A'"
    )
    bins_query = (
        "SELECT userid, period, value FROM job_usage_per_association_table "
        "WHERE username=? AND bank='A' ORDER BY period"
    )

    # existing rows are left untouched
    assert fetch(conn, checkpoint_query, "kept") == [(5000, 123.0)]
    if decay_method == "periodic":
        expected = [(5000, p, 5.0 if p == 1 else 0.0) for p in range(NUM_PERIODS)]
        assert fetch(conn, bins_query, "kept") == expected
    else:
        assert fetch(conn, bins_query, "kept") == []

    # an association without usage starts its checkpoint at 0
    assert fetch(conn, checkpoint_query, "fresh") == [(5001, 0.0)]

    # an association with usage starts its checkpoint at the time of the repair
    rows = fetch(conn, checkpoint_query, "seeded")
    assert len(rows) == 1 and rows[0][0] == 5002, rows
    assert start_time <= rows[0][1] <= time.time(), (start_time, rows)

    if decay_method == "periodic":
        # the existing usage total is kept in the current period
        assert fetch(conn, bins_query, "fresh") == [
            (5001, p, 0.0) for p in range(NUM_PERIODS)
        ]
        assert fetch(conn, bins_query, "seeded") == [
            (5002, p, 400.0 if p == 0 else 0.0) for p in range(NUM_PERIODS)
        ]
        assert fetch(conn, bins_query, "partial") == [
            (5003, 0, 300.0),
            (5003, 1, 100.0),
            (5003, 2, 0.0),
            (5003, 3, 0.0),
        ]
    else:
        assert fetch(conn, bins_query, "fresh") == []
        assert fetch(conn, bins_query, "seeded") == []
    conn.close()


def snapshot(path):
    conn = sqlite3.connect(path)
    for table, order in (
        ("job_usage_factor_table", "username, bank"),
        ("job_usage_per_association_table", "username, bank, period"),
    ):
        for row in conn.execute(f"SELECT * FROM {table} ORDER BY {order}"):
            print(f"{table}: {tuple(row)}")
    conn.close()


def add_job(path, userid, bank, seconds=100):
    # a 1-node job that just completed
    resources = {
        "version": 1,
        "execution": {
            "R_lite": [{"rank": "0", "children": {"core": "0"}}],
            "starttime": 0,
            "expiration": 0,
            "nodelist": ["fluke[0]"],
        },
    }
    now = time.time()
    conn = sqlite3.connect(path)
    conn.execute(
        "INSERT INTO jobs "
        "(id, userid, bank, t_submit, t_run, t_inactive, ranks, R, jobspec) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            userid,
            userid,
            bank,
            now - seconds,
            now - seconds,
            now,
            "0",
            json.dumps(resources),
            "{}",
        ),
    )
    conn.commit()
    conn.close()


def main():
    cmd, path = sys.argv[1], sys.argv[2]
    if cmd == "setup":
        setup(path, sys.argv[3])
    elif cmd == "check":
        check(path, sys.argv[3], float(sys.argv[4]))
    elif cmd == "snapshot":
        snapshot(path)
    elif cmd == "add-job":
        add_job(path, int(sys.argv[3]), sys.argv[4], *map(int, sys.argv[5:]))
    else:
        sys.exit(f"unknown command: {cmd}")


if __name__ == "__main__":
    main()
