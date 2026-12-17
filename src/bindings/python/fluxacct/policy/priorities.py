#!/usr/bin/env python3

###############################################################
# Copyright 2025 Lawrence Livermore National Security, LLC
# (c.f. AUTHORS, NOTICE.LLNS, COPYING)
#
# This file is part of the Flux resource manager framework.
# For details, see https://github.com/flux-framework.
#
# SPDX-License-Identifier: LGPL-3.0
###############################################################
import json

import flux
from flux.job.JobID import JobID
from fluxacct.database import schema
from fluxacct.database import sql
from fluxacct.policy import constants
from fluxacct.formatting import formatters as fmt
from fluxacct import util


###############################################################
#                                                             #
#                          Classes                            #
#                                                             #
###############################################################
class Association:
    """
    An association (a tuple of username+bank) in the flux-accounting DB.
    Args:
        username: the username of the association.
        bank: the name of the bank of the association.
        fairshare: the association's fair-share value.
    """

    def __init__(self, username, bank, fairshare):
        self.username = username
        self.bank = bank
        self.fairshare = fairshare


class Bank:
    """
    A bank in the flux-accounting DB.
    Args:
        name: the name of the bank.
        priority: the priority associated with the bank.
    """

    def __init__(self, name, priority):
        self.name = name
        self.priority = priority


class Queue:
    """
    A queue in the flux-accounting DB.
    Args:
        name: the name of the queue.
        priority: the priority associated with the queue.
    """

    def __init__(self, name, priority):
        self.name = name
        self.priority = priority


###############################################################
#                                                             #
#                     Helper Functions                        #
#                                                             #
###############################################################
def initialize_associations(cur, username, bank=None):
    """
    Create Association objects to be used when generating output for the
    "jobs" command.

    Args:
        cur: A SQLite Cursor object used to execute a query.
        username: The username of the association.
        bank: The bank name of the association. If no bank is specified, the
            query will fetch every association that has the specified username.
    """
    associations = {}
    s_assocs = "SELECT username,bank,fairshare FROM association_table WHERE username=?"

    if bank is not None:
        s_assocs += " AND bank=?"
        cur.execute(
            s_assocs,
            (
                username,
                bank,
            ),
        )
    else:
        cur.execute(s_assocs, (username,))

    result = cur.fetchall()
    if not result:
        raise ValueError(f"could not find entry for {username} in association_table")

    for row in result:
        associations[(row["username"], row["bank"])] = Association(
            username=row["username"], bank=row["bank"], fairshare=row["fairshare"]
        )

    return associations


def initialize_banks(cur, bank=None):
    """
    Create Bank objects to be used when generating output for the "jobs"
    command.

    Args:
        cur: A SQLite Cursor object used to execute a query.
        bank: The bank name. If no bank is specified, the query will fetch
            every bank and its associated priority.
    """
    banks = {}
    s_bank_prio = "SELECT bank,priority FROM bank_table"

    if bank is not None:
        s_bank_prio += " WHERE bank=?"
        cur.execute(s_bank_prio, (bank,))
    else:
        cur.execute(s_bank_prio)

    result = cur.fetchall()
    if not result:
        raise ValueError(f"could not find entry for {bank} in bank_table")

    for row in result:
        banks[row["bank"]] = Bank(name=row["bank"], priority=row["priority"])

    return banks


def initialize_queues(cur, queue=None):
    """
    Create Queue objects to be used when generating output for the "jobs"
    command.

    Args:
        cur: A SQLite Cursor object used to execute a query.
        queue: The queue name. If no queue is specified, the query will fetch
            every queue and its associated priority.
    """
    queues = {}
    s_queue_prio = "SELECT queue,priority FROM queue_table"

    if queue is not None:
        s_queue_prio += " WHERE queue=?"
        cur.execute(s_queue_prio, (queue,))
    else:
        cur.execute(s_queue_prio)

    result = cur.fetchall()
    if not result:
        # the query failed to fetch any results; since queues might not be
        # configured in flux-accounting, just return an empty dict
        return {}

    for row in result:
        queues[row["queue"]] = Queue(name=row["queue"], priority=row["priority"])

    return queues


def accounting_rpc(handle, method, payload):
    """
    Call a method of the flux-accounting service and return its result,
    decoded from JSON.
    """
    payload = {"format": "", "json": True, **payload}
    result = handle.rpc(f"accounting.{method}", payload).get()[method]
    return json.loads(result)


def fetch_banks(handle, bank=None):
    """
    Return a dict of Bank objects, keyed by bank name, from the
    flux-accounting service.

    Args:
        handle: a Flux handle.
        bank: if set, only return this bank.
    """
    rows = accounting_rpc(
        handle, "list_banks", {"fields": "bank,priority", "inactive": True}
    )
    banks = {
        row["bank"]: Bank(name=row["bank"], priority=row["priority"])
        for row in rows
        if bank is None or row["bank"] == bank
    }
    if not banks:
        raise ValueError(f"could not find entry for {bank} in bank_table")
    return banks


def fetch_queues(handle, queue=None):
    """
    Return a dict of Queue objects, keyed by queue name, from the
    flux-accounting service. Queues are optional, so the dict may be empty.

    Args:
        handle: a Flux handle.
        queue: if set, only return this queue.
    """
    try:
        rows = accounting_rpc(handle, "list_queues", {"fields": "queue,priority"})
    except OSError as exc:
        # the service returns this error from AccountingFormatter when there
        # are no queues
        if "no results found" in str(exc):
            return {}
        raise
    return {
        row["queue"]: Queue(name=row["queue"], priority=row["priority"])
        for row in rows
        if queue is None or row["queue"] == queue
    }


def check_association(handle, username, bank=None):
    """
    Raise ValueError if username has no association in the flux-accounting
    service, or none in bank if bank is set.
    """
    try:
        rows = accounting_rpc(
            handle, "view_user", {"username": username, "fields": "bank"}
        )
    except OSError as exc:
        # view_user returns this error when the user has no association
        if "not found in association_table" not in str(exc):
            raise
        rows = []
    if not any(bank is None or row["bank"] == bank for row in rows):
        raise ValueError(f"could not find entry for {username} in association_table")


def as_format_string(column_names, rows, format_string):
    """
    Format a list of rows (as lists) using a format string and column names.

    Args:
        column_names: The names of the columns, used as format placeholders.
        rows: Rows of data.
        format_string: A format string with placeholders like {COLNAME}.
    """
    try:
        header = format_string.format(**{col: col for col in column_names})
        formatted_rows = [
            format_string.format(**dict(zip(column_names, row))) for row in rows
        ]
        return "\n".join([header] + formatted_rows)
    except KeyError as exc:
        raise ValueError(
            f"Invalid column name in format string: {exc.args[0]}.\n"
            f"Available columns: {', '.join(column_names)}"
        )


def construct_priority_calculation(job, priority_weights, queues, banks):
    """
    Construct a string detailing how a job's priority was calculated.

    Args:
        job: The job for which priority is being calculated.
        priority_weights: A dictionary containing the weight for each factor responsible
            for calculating a job's priority.
        queues: A dictionary containing queues and their associated priorities.
        banks: A dictionary containing banks and their associated priorities.
    """
    # a specific job ID or set of job IDs were passed; walk through calculation
    row = f"{JobID(job.id).f58}\n"
    # display header
    row += (
        "= (FAIRSHARE * FAIRSHARE_WEIGHT) + (QUEUE_PRIORITY * QUEUE_WEIGHT) + "
        "(BANK_PRIORITY * BANK_WEIGHT) + (URGENCY_WEIGHT * (URGENCY - 16))\n"
    )
    row += (
        f"= ({job.annotations.user.fairshare} * "
        f"{priority_weights.get('fairshare', 0)}) + "
        f"({getattr(queues.get(job.queue), 'priority', 0)} * "
        f"{priority_weights.get('queue', 0)}) + "
        f"({banks[job.bank].priority} * {priority_weights.get('bank', 0)}) + "
        f"({priority_weights.get('urgency', 0)} * ({job.urgency} - 16))\n"
    )
    # calculate individual factors
    comp_fshare = job.annotations.user.fairshare * priority_weights.get("fairshare", 0)
    comp_queue = getattr(queues.get(job.queue), "priority", 0) * priority_weights.get(
        "queue", 0
    )
    comp_bank = banks[job.bank].priority * priority_weights.get("bank", 0)
    comp_urgency = priority_weights.get("urgency", 0) * (job.urgency - 16)
    row += f"= {comp_fshare} + {comp_queue} + {comp_bank} + {comp_urgency}\n"
    # display final priority
    row += f"= {job.priority}\n"

    return row


###############################################################
#                                                             #
#                   Subcommand Functions                      #
#                                                             #
###############################################################
def view_factor(conn, factor, json_fmt=False, format_string=""):
    """
    View the integer weight for a particular priority factor in the plugin.

    Args:
        conn: the SQLite Connection object.
        factor: the name of the priority factor.
    """
    cur = conn.cursor()
    cur.execute("SELECT * FROM priority_factor_weight_table WHERE factor=?", (factor,))
    formatter = fmt.PriorityFactorFormatter(cur, factor)
    if format_string != "":
        return formatter.as_format_string(format_string)
    if json_fmt:
        return formatter.as_json()
    return formatter.as_table()


def edit_factor(conn, factor, weight):
    """
    Edit the integer weight for a particular priority factor in the plugin.

    Args:
        conn: the SQLite Connection object.
        factor: the name of the priority factor.
        weight: the new integer weight associated with the priority factor.
    """
    if factor not in constants.PRIORITY_FACTORS:
        raise ValueError(
            f"factor {factor} not found in priority_factor_weight_table; "
            f"available factors are {','.join(constants.PRIORITY_FACTORS)}"
        )
    cur = conn.cursor()
    cur.execute(
        "UPDATE priority_factor_weight_table SET weight=? WHERE factor=?",
        (
            weight,
            factor,
        ),
    )
    conn.commit()

    return 0


def list_factors(conn, cols=None, json_fmt=False, format_string=""):
    """
    List all factors in priority_factor_weight_table.

    Args:
        cols: a list of columns from the table to include in the output. By default, all
            columns are included.
        json_fmt: output data in JSON format. By default, the format of any returned data
            returned data is in a table format.
        format_string: a format string defining how each row should be formatted. Column
            names should be used as placeholders.
    """
    # use all column names if none are passed in
    cols = cols or schema.PRIORITY_FACTOR_WEIGHTS_TABLE

    cur = conn.cursor()

    sql.validate_columns(cols, schema.PRIORITY_FACTOR_WEIGHTS_TABLE)
    # construct SELECT statement
    select_stmt = f"SELECT {', '.join(cols)} FROM priority_factor_weight_table"
    cur.execute(select_stmt)

    # initialize AccountingFormatter object
    formatter = fmt.AccountingFormatter(cur)
    if format_string != "":
        return formatter.as_format_string(format_string)
    if json_fmt:
        return formatter.as_json()
    return formatter.as_table()


def reset_factors(conn):
    """
    Reset the configuration for the priority factors in priority_factor_weight_table
    by re-inserting the factors and their original weight back in the database.

    Args:
        conn: the SQLite Connection object.
    """
    cur = conn.cursor()

    cur.execute(
        f"INSERT INTO priority_factor_weight_table (factor, weight) "
        f"VALUES ('fairshare', {constants.FSHARE_WEIGHT_DEFAULT}) "
        f"ON CONFLICT(factor) DO UPDATE SET weight = excluded.weight;"
    )
    cur.execute(
        f"INSERT INTO priority_factor_weight_table (factor, weight) "
        f"VALUES ('queue', {constants.QUEUE_WEIGHT_DEFAULT}) "
        f"ON CONFLICT(factor) DO UPDATE SET weight = excluded.weight;"
    )
    cur.execute(
        f"INSERT INTO priority_factor_weight_table (factor, weight) "
        f"VALUES ('bank', {constants.BANK_WEIGHT_DEFAULT}) "
        f"ON CONFLICT(factor) DO UPDATE SET weight = excluded.weight;"
    )
    cur.execute(
        f"INSERT INTO priority_factor_weight_table (factor, weight) "
        f"VALUES ('urgency', {constants.URGENCY_WEIGHT_DEFAULT}) "
        f"ON CONFLICT(factor) DO UPDATE SET weight = excluded.weight;"
    )

    conn.commit()
    return 0


def estimate_priority_rows(bank=None, all_banks=False, queue=None, urgency=16):
    """
    Estimate the priority a submitted job would receive from the
    multi-factor priority plugin.
    """
    payload = {"all_banks": all_banks, "urgency": urgency}
    if bank is not None:
        payload["bank"] = bank
    if queue is not None:
        payload["queue"] = queue

    response = flux.Flux().rpc("job-manager.mf_priority.estimate", payload).get()
    return response["priorities"]


def format_priority_estimates(rows, json_fmt=False):
    """Format priority estimate rows for command output."""
    if json_fmt:
        return json.dumps(rows, indent=2)

    header = f"{'BANK':<16}{'QUEUE':<16}{'URGENCY':<9}" f"{'PRIORITY':<12}{'ERROR'}"
    formatted_rows = []
    for row in rows:
        formatted_rows.append(
            f"{row['bank']:<16}"
            f"{row['queue'] or '':<16}"
            f"{row['urgency']:<9}"
            f"{row['priority'] if row['priority'] is not None else '':<12}"
            f"{row['error'] or ''}"
        )
    return f"{header}\n" + "\n".join(formatted_rows)


def estimate_priority_succeeded(rows):
    """Return True if at least one estimate row has a calculated priority."""
    return any(row.get("priority") is not None for row in rows)


def client_job_priorities(handle, username, bank=None, queue=None, **kwargs):
    """
    List a breakdown of job priorities for the "jobs" command, run by the
    user. Get the bank and queue priorities and the factor weights from the
    flux-accounting service.
    """
    check_association(handle, username, bank)
    banks = fetch_banks(handle, bank)
    queues = fetch_queues(handle, queue)
    priority_weights = {
        row["factor"]: row["weight"]
        for row in accounting_rpc(handle, "list_factors", {})
    }
    return job_priorities(
        handle, username, banks, queues, priority_weights, bank, queue, **kwargs
    )


def job_priorities(
    handle,
    username,
    banks,
    queues,
    priority_weights,
    bank=None,
    queue=None,
    format_string=None,
    filters=None,
    max_entries=0,
    since="0.0",
    jobids=None,
    verbose=False,
):
    """
    List a breakdown for the priority calculation for every active job for a given
    username. Filter the user's jobs by bank and/or by queue.

    Jobs are listed with the credentials of handle, so job-list applies its
    access policy (e.g. access.private-mode) to that user.

    Args:
        handle: a Flux handle.
        username: the username of the association.
        banks: a dict of Bank objects, keyed by bank name.
        queues: a dict of Queue objects, keyed by queue name.
        priority_weights: a dict of the integer weight of each priority factor.
        bank: filter jobs by a bank.
        queue: filter jobs by a queue.
        format_string: optional format string for custom output.
        states: filter jobs by specific states.
        max_entries: the maximum number of job records to return.
        since: filter jobs that have become inactive since a certain timestamp.
    """
    # convert a potential string timestamp (e.g. "2025-05-20 08:00:00") to a
    # seconds-since-epoch timestamp
    since = float(util.parse_timestamp(since))
    # ensure args.since is in the past
    if since > flux.util.parse_datetime("now").timestamp():
        raise ValueError(f"--since appears to be in the future: {since}")

    joblist = (
        flux.job.JobList(
            handle,
            max_entries=max_entries,
            user=username,
            queue=queue,
            since=since,
            ids=jobids,
        )
        if queue
        else flux.job.JobList(
            handle,
            max_entries=max_entries,
            user=username,
            since=since,
            ids=jobids,
        )
    )
    if filters:
        for filt in filters.split(","):
            joblist.add_filter(filt)
    jobs = list(joblist.jobs())

    if verbose:
        rows = ""
        for job in jobs:
            rows += construct_priority_calculation(job, priority_weights, queues, banks)
        return rows

    row_dicts = []
    for job in jobs:
        # the following if-condition will return all jobs (regardless of bank) if one
        # is not specified or will just filter jobs based on a specific bank since
        # JobList() does not filter on bank
        if bank is None or job.bank == bank:
            row = {
                "JOBID": JobID(job.id).f58,
                "USER": job.username,
                "BANK": job.bank,
                "BANKPRIO": banks[job.bank].priority,
                "BANKFACT": priority_weights.get("bank", 0),
                "QUEUE": job.queue,
                # if queues are not configured in flux-accounting, the "queues" dict
                # will have no values in it, so we need to make sure that this has a
                # default of 0 to indicate it is not affecting a job's priority
                "QPRIO": getattr(queues.get(job.queue), "priority", 0),
                "QFACT": priority_weights.get("queue", 0),
                "FAIRSHARE": job.annotations.user.fairshare,
                "FSFACTOR": priority_weights.get("fairshare", 0),
                "URGENCY": job.urgency,
                "URGFACT": priority_weights.get("urgency", 0),
                "PRIORITY": job.priority,
            }
            row_dicts.append(row)

    if format_string:
        column_names = list(row_dicts[0].keys()) if row_dicts else []
        rows = [list(row.values()) for row in row_dicts]
        return as_format_string(column_names, rows, format_string)

    # use default formatting
    header = (
        f"{'JOBID':<15}{'USER':<9}"
        f"{'BANK':<8}{'BANKPRIO':<10}{'BANKFACT':<10}"
        f"{'QUEUE':<8}{'QPRIO':<7}{'QFACT':<7}"
        f"{'FAIRSHARE':<10}{'FSFACTOR':<10}"
        f"{'URGENCY':<8}{'URGFACT':<8}"
        f"{'PRIORITY':<8}"
    )
    rows = [
        f"{r['JOBID']:<15}{r['USER']:<9}"
        f"{r['BANK']:<8}{r['BANKPRIO']:<10}{r['BANKFACT']:<10}"
        f"{r['QUEUE']:<8}{r['QPRIO']:<7}{r['QFACT']:<7}"
        f"{r['FAIRSHARE']:<10}{r['FSFACTOR']:<10}"
        f"{r['URGENCY']:<8}{r['URGFACT']:<8}"
        f"{r['PRIORITY']:<8}"
        for r in row_dicts
    ]
    return f"{header}\n" + "\n".join(rows)
