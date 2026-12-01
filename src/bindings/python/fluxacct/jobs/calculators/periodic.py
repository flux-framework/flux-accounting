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
import logging
import math
import sqlite3
import time
from collections import defaultdict

from fluxacct.jobs import records as j
from fluxacct.jobs.calculators.base import (
    get_new_job_rows,
    calculate_weighted_usage,
    get_usage_weights,
    calc_bank_usage_tree,
    update_project_usage,
    update_project_usage_state,
    get_new_project_job_rows,
    JobUsageCalculator,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s: %(levelname)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
LOGGER = logging.getLogger("fluxacct.jobs.usage")


class PeriodicUsageCalculator(JobUsageCalculator):
    """Current half-life based job-usage calculation strategy."""

    def update_t_inactive(self, last_t_inactive, user, bank):
        """
        Save the timestamp of the most recent inactive job for the association.
        """
        u_ts = """
            UPDATE job_usage_factor_table SET last_job_timestamp=? WHERE username=? AND bank=?
            """
        self.conn.execute(
            u_ts,
            (
                last_t_inactive,
                user,
                bank,
            ),
        )

    def update_curr_usg_col(self, usg_h, user, bank, userid):
        """
        Write the current job usage factor for the association to the
        job_usage_factor_table.
        """
        self.conn.execute(
            """
            INSERT INTO job_usage_per_association_table (username, userid, bank, period, value)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (username, bank, period) DO UPDATE SET value=excluded.value
            """,
            (user, userid, bank, 0, usg_h),
        )

    def apply_decay_factor(self, user, bank):
        """
        Apply a decay factor to an association's job usage period values. Since
        this helper issues a write to the flux-accounting DB and does not have a
        .commit() call after the update, this function should be called inside
        of a SQLite TRANSACTION.

        Args:
            user: The username of the association.
            bank: The bank name of the association.
        """
        cur = self.conn.cursor()
        cur.execute("SELECT value FROM config_table WHERE key='decay_factor'")
        row = cur.fetchone()
        # if decay_factor is not configured, fall back to 0.5
        decay = float(row[0]) if row else 0.5

        # fetch all periods ordered from oldest to most recent so we can shift
        # values forward without overwriting anything we haven't read yet
        cur.execute(
            """
            SELECT period, value FROM job_usage_per_association_table
            WHERE username=? AND bank=?
            ORDER BY period DESC
            """,
            (user, bank),
        )
        periods = cur.fetchall()

        for period, value in periods:
            # the oldest period just gets dropped off the end since it no longer
            # affects historical usage
            next_period = period + 1
            cur.execute(
                """
                UPDATE job_usage_per_association_table SET value=?
                WHERE username=? AND bank=? AND period=?
                """,
                (value * decay, user, bank, next_period),
            )

        # period 0 will be written with the current period's usage
        cur.execute(
            """
            UPDATE job_usage_per_association_table SET value=0.0
            WHERE username=? AND bank=? AND period=0
            """,
            (user, bank),
        )

        # return the sum of all periods excluding period 0 since that will be
        # written separately
        cur.execute(
            """
            SELECT SUM(value) FROM job_usage_per_association_table
            WHERE username=? AND bank=? AND period > 0
            """,
            (user, bank),
        )
        result = cur.fetchone()
        return result[0] if result[0] is not None else 0.0

    def calc_usage_factor(
        self,
        pdhl,
        user,
        bank,
        userid,
        end_hl,
        user_jobs,
        node_weight,
        core_weight,
        gpu_weight,
    ):
        cur = self.conn.cursor()

        # fetch all current period values for this association
        cur.execute(
            """
            SELECT period, value FROM job_usage_per_association_table
            WHERE username=? AND bank=?
            ORDER BY period ASC
            """,
            (user, bank),
        )
        period_rows = cur.fetchall()
        usage_factors = [row[1] for row in period_rows]

        # hl_period represents the number of seconds that represent one usage bin
        hl_period = pdhl

        last_t_inactive = 0.0
        usg_current = 0.0

        if len(user_jobs) > 0:
            user_jobs.sort(key=lambda job: job.t_inactive)

            per_job_factors = []
            for job in user_jobs:
                per_job_factors.append(
                    calculate_weighted_usage(
                        job,
                        node_weight,
                        core_weight,
                        gpu_weight,
                    )
                )

            last_t_inactive = user_jobs[-1].t_inactive
            usg_current = sum(per_job_factors)

            self.update_t_inactive(last_t_inactive, user, bank)

        if len(user_jobs) == 0 and (float(end_hl) > (time.time() - hl_period)):
            # no new jobs in the current half-life period; the job usage for the
            # association stays exactly the same
            usg_historical = sum(usage_factors)
        elif len(user_jobs) == 0 and (float(end_hl) < (time.time() - hl_period)):
            # no new jobs in the new half-life period; previous job usage periods
            # need to have a half-life decay applied to them
            usg_historical = self.apply_decay_factor(user, bank)

            self.update_curr_usg_col(
                usg_current,
                user,
                bank,
                userid,
            )
            self.update_usage_col(usg_historical, user, bank)
        elif (last_t_inactive - float(end_hl)) < hl_period:
            # found new jobs in the current half-life period; we need to 1) add
            # the new jobs to the current usage period, and 2) update the
            # historical usage period
            usg_current += usage_factors[0]
            usg_historical = usg_current + sum(usage_factors[1:])

            self.update_curr_usg_col(usg_current, user, bank, userid)
            self.update_usage_col(usg_historical, user, bank)
        else:
            # found new jobs in the new half-life period
            # apply decay factor to past usage periods of a user's jobs
            usg_past = self.apply_decay_factor(user, bank)
            usg_historical = usg_current + usg_past

            self.update_curr_usg_col(usg_current, user, bank, userid)
            self.update_usage_col(usg_historical, user, bank)

        return usg_historical

    def check_end_hl(self, pdhl):
        hl_period = pdhl

        cur = self.conn.cursor()

        # fetch timestamp of the end of the current half-life period
        s_end_hl = """
            SELECT end_half_life_period
            FROM t_half_life_period_table
            WHERE cluster='cluster'
            """
        cur.execute(s_end_hl)
        row = cur.fetchone()
        end_hl = row[0]

        if float(end_hl) < (time.time() - hl_period):
            # update new end of half-life period timestamp
            update_timestamp_stmt = """
                UPDATE t_half_life_period_table
                SET end_half_life_period=?
                WHERE cluster='cluster'
                """
            self.conn.execute(update_timestamp_stmt, ((float(end_hl) + hl_period),))

    def advance_decay_for_import(self, now):
        """Age existing bins before an import seeds the current period."""
        cur = self.conn.cursor()
        end = float(
            cur.execute(
                "SELECT end_half_life_period FROM t_half_life_period_table "
                "WHERE cluster='cluster'"
            ).fetchone()[0]
        )
        half_life = float(
            cur.execute(
                "SELECT value FROM config_table WHERE key='priority_decay_half_life'"
            ).fetchone()[0]
        )
        if half_life <= 0:
            raise ValueError("priority_decay_half_life must be greater than 0")
        cutoff = now - half_life
        if end >= cutoff:
            return

        periods = math.ceil((cutoff - end) / half_life)
        associations = cur.execute("""
            SELECT username, bank, MAX(period)
            FROM job_usage_per_association_table
            JOIN association_table USING (username, bank)
            GROUP BY username, bank
            """).fetchall()
        for username, bank, max_period in associations:
            total = 0.0
            if periods > max_period:
                # Even the newest pre-import bin has expired.
                cur.execute(
                    "UPDATE job_usage_per_association_table SET value=0.0 "
                    "WHERE username=? AND bank=?",
                    (username, bank),
                )
            else:
                for _ in range(periods):
                    total = self.apply_decay_factor(username, bank)
            self.update_usage_col(total, username, bank)
        cur.execute(
            "UPDATE t_half_life_period_table SET end_half_life_period=? "
            "WHERE cluster='cluster'",
            (max(cutoff, end + periods * half_life),),
        )

    def update(self):
        LOGGER.info(
            "beginning job-usage update for flux-accounting DB; "
            "slow response times may occur"
        )
        self.conn.row_factory = sqlite3.Row
        cur = self.conn.cursor()

        with self.conn:
            # fetch timestamp of the end of the current half-life period
            s_end_hl = """
                SELECT end_half_life_period FROM t_half_life_period_table WHERE cluster='cluster'
                """
            cur.execute(s_end_hl)
            row = cur.fetchone()
            end_hl = row[0]

            # fetch usage weights with fallback defaults
            node_weight, core_weight, gpu_weight = get_usage_weights(cur)

            # begin transaction for all of the updates in the DB
            self.conn.execute("BEGIN TRANSACTION")
            s_assoc = """
                SELECT a.username, a.userid, a.bank, a.default_bank, j.last_job_timestamp
                FROM association_table a
                LEFT JOIN job_usage_factor_table j
                ON a.username = j.username AND a.bank = j.bank
                """
            cur.execute(s_assoc)
            result = cur.fetchall()

            # fetch new jobs for every association based on their last completed job
            new_jobs = get_new_job_rows(cur)
            new_job_records = j.convert_to_obj(new_jobs)
            new_project_jobs = get_new_project_job_rows(cur)
            new_project_job_records = j.convert_to_obj(new_project_jobs)
            # convert new jobs to a dictionary where the key is a tuple of the
            # user ID and bank associated with the job
            association_jobs = defaultdict(list)
            for job in new_job_records:
                key = (job.userid, job.bank)
                association_jobs[key].append(job)

            # get PriorityDecayHalfLife
            pdhl = float(
                cur.execute(
                    "SELECT value FROM config_table WHERE key='priority_decay_half_life'"
                ).fetchone()[0]
            )

            # update the job usage for every user in the association_table
            for row in result:
                self.calc_usage_factor(
                    pdhl=pdhl,
                    user=row["username"],
                    bank=row["bank"],
                    userid=row["userid"],
                    end_hl=end_hl,
                    user_jobs=association_jobs[(row["userid"], row["bank"])],
                    node_weight=node_weight,
                    core_weight=core_weight,
                    gpu_weight=gpu_weight,
                )

            # find the root bank in the flux-accounting database
            s_root_bank = "SELECT bank FROM bank_table WHERE parent_bank=''"
            cur.execute(s_root_bank)
            result = cur.fetchall()
            parent_bank = result[0][0]  # store the name of the root bank

            # update the job usage for every bank in the bank_table
            calc_bank_usage_tree(cur, parent_bank)

            # add newly completed jobs to their registered projects' usage
            update_project_usage(
                cur,
                new_project_job_records,
                node_weight,
                core_weight,
                gpu_weight,
            )
            update_project_usage_state(cur, new_project_jobs)

            self.check_end_hl(pdhl)

            LOGGER.info("job-usage update for flux-accounting DB now complete")

            return 0
