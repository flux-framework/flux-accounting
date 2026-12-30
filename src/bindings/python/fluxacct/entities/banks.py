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
import math
import sqlite3

from fluxacct.database import schema
from fluxacct.database import sql
from fluxacct.entities import associations as u
from fluxacct.jobs.calculators.base import calc_bank_usage_tree
from fluxacct import util
from fluxacct.util import with_cursor


###############################################################
#                                                             #
#                      Helper Functions                       #
#                                                             #
###############################################################
def validate_parent_bank(cur, parent_bank):
    try:
        cur.execute("SELECT shares FROM bank_table WHERE bank=?", (parent_bank,))
        result = cur.fetchone()
        if result is None:
            raise ValueError(parent_bank)

        return 0
    except sqlite3.OperationalError as exc:
        raise sqlite3.OperationalError(f"an sqlite3.OperationalError occurred: {exc}")


def bank_is_active(cur, bank, parent_bank):
    """Check if the bank already exists and is active."""
    cur.execute(
        "SELECT active FROM bank_table WHERE bank=? AND parent_bank=?",
        (
            bank,
            parent_bank,
        ),
    )
    is_active = cur.fetchall()
    if len(is_active) > 0 and is_active[0][0] == 1:
        return True

    return False


def check_if_bank_disabled(cur, bank, parent_bank):
    """
    Check if the bank already exists but was disabled first. If so, just
    update the 'active' column in the already existing row.
    """
    cur.execute(
        "SELECT * FROM bank_table WHERE bank=? AND parent_bank=?",
        (bank, parent_bank),
    )
    result = cur.fetchall()
    if len(result) == 1:
        return True

    return False


def reactivate_bank(conn, cur, bank, parent_bank):
    """Re-enable the bank by setting 'active' to 1."""
    cur.execute(
        "UPDATE bank_table SET active=1 WHERE bank=? AND parent_bank=?",
        (
            bank,
            parent_bank,
        ),
    )
    conn.commit()


def _require_no_associations(cur, bank):
    cur.execute("SELECT 1 FROM association_table WHERE bank=? LIMIT 1", (bank,))
    if cur.fetchone() is not None:
        raise ValueError(
            "banks cannot be added to a bank that currently has associations in it"
        )


def _require_parent_outside_subtree(cur, bank, parent_bank):
    cur.execute(
        """
        WITH RECURSIVE subtree(bank) AS (
            SELECT bank FROM bank_table WHERE bank=?
            UNION
            SELECT b.bank FROM bank_table b
            JOIN subtree s ON b.parent_bank = s.bank
        )
        SELECT 1 FROM subtree WHERE bank=? LIMIT 1
        """,
        (bank, parent_bank),
    )
    if cur.fetchone() is not None:
        raise ValueError("a bank cannot be moved under itself or one of its sub-banks")


###############################################################
#                                                             #
#                   Subcommand Functions                      #
#                                                             #
###############################################################


def _build_sharetree(cur):
    """Build hierarchical sharetree with normalized shares and usage."""
    sharetree = {}

    # get root bank
    cur.execute("SELECT bank, shares, job_usage FROM bank_table WHERE parent_bank=''")
    root = cur.fetchone()
    if not root:
        raise ValueError("No root bank found in bank_table")

    root_bank_name, root_shares, root_usage = root
    fqname = f"/{root_bank_name}/"
    sharetree[fqname] = {
        "name": fqname,
        "shortname": root_bank_name,
        "parent": "",
        "children": [],
        "shares": root_shares,
        "nshares": 1.0,
        "usage": root_usage,
        "nusage": 1.0,
        "priority": float("nan"),
        "fshare": float("inf"),
        "depth": 0,
        "isuser": False,
    }

    # recursively build tree
    def build_tree(parent_name, parent_fqname, depth):
        # get sub-banks
        cur.execute(
            "SELECT bank, shares, job_usage FROM bank_table "
            "WHERE parent_bank=? ORDER BY bank",
            (parent_name,),
        )
        for row in cur.fetchall():
            bank_name, shares, usage = row
            child_fqname = f"{parent_fqname}{bank_name}/"
            sharetree[parent_fqname]["children"].append(bank_name)
            sharetree[child_fqname] = {
                "name": child_fqname,
                "shortname": bank_name,
                "parent": parent_fqname,
                "children": [],
                "shares": shares,
                "nshares": 0.0,
                "usage": usage,
                "nusage": 0.0,
                "priority": float("nan"),
                "fshare": float("nan"),
                "depth": depth,
                "isuser": False,
            }
            build_tree(bank_name, child_fqname, depth + 1)

        # get users under this bank
        cur.execute(
            """SELECT username, shares, job_usage, fairshare
               FROM association_table WHERE bank=? ORDER BY username""",
            (parent_name,),
        )
        for row in cur.fetchall():
            username, shares, usage, fshare = row
            user_fqname = f"{parent_fqname}{username}/"
            sharetree[parent_fqname]["children"].append(username)
            sharetree[user_fqname] = {
                "name": user_fqname,
                "shortname": username,
                "parent": parent_fqname,
                "children": [],
                "shares": shares,
                "nshares": 0.0,
                "usage": usage,
                "nusage": 0.0,
                "priority": float("nan"),
                "fshare": fshare,
                "depth": depth,
                "isuser": True,
            }

    build_tree(root_bank_name, fqname, 1)

    # calculate normalized shares and usage
    root_node = sharetree[f"/{root_bank_name}/"]

    # calculate normalized shares
    nodes_by_depth = sorted(sharetree.values(), key=lambda n: n["depth"])
    for node in nodes_by_depth:
        if node["shortname"] == root_bank_name or not node["parent"]:
            continue

        parent = sharetree[node["parent"]]
        sibling_shares = sum(
            sharetree[f"{node['parent']}{child}/"]["shares"]
            for child in parent["children"]
            if sharetree[f"{node['parent']}{child}/"]["isuser"] == node["isuser"]
        )
        if sibling_shares > 0:
            fraction = node["shares"] / sibling_shares
            node["nshares"] = fraction * parent["nshares"]

    # calculate normalized usage
    if root_node["usage"] > 0:
        for node in sharetree.values():
            node["nusage"] = node["usage"] / root_node["usage"]

    return sharetree


def _bank_info_node(node):
    """Return the fields of a sharetree node that bank-info displays."""
    data = {
        key: node[key]
        for key in (
            "shortname",
            "depth",
            "isuser",
            "shares",
            "nshares",
            "usage",
            "nusage",
            "fshare",
        )
    }
    # nan and inf are not valid JSON, so send them as strings
    for key in ("nshares", "usage", "nusage", "fshare"):
        if isinstance(data[key], float) and not math.isfinite(data[key]):
            data[key] = str(data[key])
    return data


@with_cursor
def add_bank(
    conn, cur, bank, shares, parent_bank="", priority=0.0, ignore_older_than=0
):
    if parent_bank == "":
        # a root bank is trying to be added; check that one does not already exist
        cur.execute("SELECT * FROM bank_table WHERE parent_bank=''")
        if len(cur.fetchall()) > 0:
            raise ValueError(f"bank_table already has a root bank")

    # "DNE" is a special bank name reserved for holding a user's submitted job in
    # mf_priority.cpp while it waits for valid flux-accounting data from the SQLite DB
    if bank == "DNE":
        raise ValueError(
            '"DNE" is a reserved keyword in flux-accounting; '
            "please choose a different name"
        )

    # if the parent bank is not "", that means the bank trying
    # to be added wants to be placed under an existing parent bank
    try:
        if parent_bank != "":
            validate_parent_bank(cur, parent_bank)
    except ValueError as bad_parent_bank:
        raise ValueError(f"parent bank {bad_parent_bank} not found in bank table")

    _require_no_associations(cur, parent_bank)

    # check if bank already exists and is active in bank_table; if so, raise
    # a sqlite3.IntegrityError
    if bank_is_active(cur, bank, parent_bank):
        raise sqlite3.IntegrityError(f"bank {bank} already exists in bank_table")

    # if true, bank already exists in table but is not
    # active, so re-activate the bank and return
    if check_if_bank_disabled(cur, bank, parent_bank):
        reactivate_bank(conn, cur, bank, parent_bank)
        return 0

    # convert to a timestamp
    ignore_older_than = int(util.parse_timestamp(ignore_older_than))

    # insert the bank values into the database
    try:
        cur.execute(
            """
            INSERT INTO bank_table (
                bank,
                parent_bank,
                shares,
                priority,
                ignore_older_than
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (bank, parent_bank, shares, priority, ignore_older_than),
        )
        # commit changes
        conn.commit()

        return 0
    # make sure entry is unique
    except sqlite3.IntegrityError:
        raise sqlite3.IntegrityError(f"bank {bank} already exists in bank_table")


def _bank_tree(cur, bank, concise=False, active=False, depth=0):
    """
    Return the sub-banks of bank, and the associations under its leaf banks,
    as a list of nodes in the order they are displayed in a tree.
    """
    # fetch direct sub banks
    cur.execute(
        "SELECT bank,active,shares,job_usage FROM bank_table WHERE parent_bank=?",
        (bank,),
    )
    sub_banks = cur.fetchall()
    if not sub_banks:
        # leaf bank: list users
        select_stmt = (
            "SELECT username,shares,job_usage,fairshare,active FROM association_table "
            "WHERE bank=?"
        )
        if concise:
            # only display associations that have a job usage value greater than 0
            select_stmt += " AND job_usage > 0"
        if active:
            # only display associations that are currently active under this bank
            select_stmt += " AND active=1"
        cur.execute(select_stmt, (bank,))
        return [
            {"type": "user", "depth": depth, "bank": bank, **dict(user)}
            for user in cur.fetchall()
        ]

    nodes = []
    for sub_bank in sub_banks:
        nodes.append({"type": "bank", "depth": depth, **dict(sub_bank)})
        nodes.extend(_bank_tree(cur, sub_bank["bank"], concise, active, depth + 1))
    return nodes


@with_cursor
def view_bank(
    conn,
    cur,
    bank,
    tree=False,
    users=False,
    cols=None,
    concise=False,
    active=False,
):
    """
    View a bank in bank_table.

    Args:
        bank: the name of the bank.
        tree: also return the sub-banks and associations under the bank.
        users: also return the associations in the bank.
        cols: a list of columns from the table to include in the output. By default, all
            columns are included.
        concise: only include associations that have a job usage value > 0.
        active: only include associations that are active.

    Returns:
        the bank as {"columns": [...], "rows": [...]}, with the nodes of the tree under
        "tree" if tree is set and the associations as {"columns", "rows"} under
        "users" if users is set.
    """
    if tree and cols is not None:
        # tree format cannot be combined with custom formatting, so raise an Exception
        raise ValueError(f"--tree option does not support custom formatting")

    # use all column names if none are passed in
    cols = cols or schema.BANK_TABLE

    sql.validate_columns(cols, schema.BANK_TABLE)
    # construct SELECT statement
    select_stmt = f"SELECT {', '.join(cols)} FROM bank_table WHERE bank=?"
    cur.execute(select_stmt, (bank,))
    result = sql.query_result(cur)
    if not result["rows"]:
        raise ValueError(f"bank {bank} not found in bank_table")

    if tree:
        result["tree"] = _bank_tree(cur, bank, concise, active)
    if users:
        select_stmt = (
            "SELECT username,active,default_bank,shares,job_usage,fairshare "
            "FROM association_table WHERE bank=?"
        )
        if concise:
            select_stmt += " AND job_usage > 0"
        if active:
            select_stmt += " AND active=1"
        cur.execute(select_stmt, (bank,))
        result["users"] = sql.query_result(cur)
    return result


@with_cursor
def delete_bank(conn, cur, bank, force=False):
    """
    Deactivate a bank row in the bank_table by setting its 'active' status to 0.
    If force=True, actually remove the bank row from the bank_table. If the bank contains
    multiple sub-banks and associations, either disable or actually remove those rows as
    well.

    Args:
        conn: The SQLite Connection object
        bank: the name of the bank
        force: an option to actually remove the row from the bank_table instead of
            just setting the 'active' column to 0.
    """
    if force:
        sql_stmt = "DELETE FROM bank_table WHERE bank=?"
    else:
        sql_stmt = "UPDATE bank_table SET active=0 WHERE bank=?"

    try:
        cur.execute(sql_stmt, (bank,))

        # helper function to traverse the bank table and disable all of its sub banks
        def get_sub_banks(bank):
            select_stmt = "SELECT bank FROM bank_table WHERE parent_bank=?"
            cur.execute(select_stmt, (bank,))
            result = cur.fetchall()

            # we've reached a bank with no sub banks
            if len(result) == 0:
                select_assoc_stmt = """
                    SELECT username, bank
                    FROM association_table WHERE bank=?
                    """
                for assoc_row in cur.execute(select_assoc_stmt, (bank,)):
                    # pylint: disable=no-value-for-parameter
                    u.delete_user(
                        conn,
                        username=assoc_row["username"],
                        bank=assoc_row["bank"],
                        force=force,
                    )
            # else, disable all of its sub banks and continue traversing
            else:
                for row in result:
                    cur.execute(sql_stmt, (row["bank"],))
                    get_sub_banks(row["bank"])

        get_sub_banks(bank)
        if force:
            # we also need to update the job usage for the rest of the hierarchy as a
            # result of the bank (which may or may not have usage) no longer being in
            # the database hierarchy; start from the root bank and work down
            s_root_bank = "SELECT bank FROM bank_table WHERE parent_bank=''"
            cur.execute(s_root_bank)
            root_bank = cur.fetchone()[0]
            calc_bank_usage_tree(cur, root_bank)
    # if an exception occurs while recursively deleting
    # the parent banks, then throw the exception and roll
    # back the changes made to the DB
    except sqlite3.OperationalError as exc:
        conn.rollback()
        raise sqlite3.OperationalError(f"an sqlite3.OperationalError occurred: {exc}")

    # commit changes
    conn.commit()
    return 0


@with_cursor
def edit_bank(
    conn,
    cur,
    bank=None,
    shares=None,
    parent_bank=None,
    priority=None,
    ignore_older_than=None,
):
    params = locals()
    if ignore_older_than is not None:
        params["ignore_older_than"] = int(util.parse_timestamp(ignore_older_than))
    if parent_bank is not None:
        try:
            validate_parent_bank(cur, parent_bank)
        except ValueError as bad_parent_bank:
            raise ValueError(f"parent bank {bad_parent_bank} not found in bank table")
        _require_parent_outside_subtree(cur, bank, parent_bank)
        _require_no_associations(cur, parent_bank)

    editable_fields = [
        "shares",
        "parent_bank",
        "priority",
        "ignore_older_than",
    ]

    for field in editable_fields:
        if params[field] is not None:
            if field == "shares":
                if int(shares) <= 0:
                    raise ValueError("new shares amount must be > 0")

            update_stmt = "UPDATE bank_table SET " + field

            update_stmt += "=? WHERE bank=?"
            tup = (
                params[field],
                bank,
            )
            cur.execute(update_stmt, tup)

    # commit changes
    conn.commit()

    return 0


@with_cursor
def list_banks(conn, cur, inactive=False, cols=None):
    """
    List all banks in bank_table.

    Args:
        inactive: whether to include inactive banks. By default, only banks that are
            active will be included in the output.
        cols: a list of columns from the table to include in the output. By default, all
            columns are included.

    Returns:
        the banks as {"columns": [...], "rows": [...]}.
    """
    # use all column names if none are passed in
    cols = cols or schema.BANK_TABLE

    sql.validate_columns(cols, schema.BANK_TABLE)
    # construct SELECT statement
    select_stmt = f"SELECT {', '.join(cols)} FROM bank_table"
    if not inactive:
        select_stmt += " WHERE active=1"
    cur.execute(select_stmt)

    return sql.query_result(cur)


@with_cursor
def bank_info(
    conn,
    cur,
    tree=None,
    tree_no_users=None,
    to_root=None,
    user=None,
    exclude=None,
):
    """
    Get fairshare and priority information for banks and users.

    Args:
        tree: bank name to display all children of, including users
        tree_no_users: bank name to display all children of, excluding users
        to_root: bank name to display all parents for up to root
        user: username to query
        exclude: do not display this bank in output

    Returns:
        {"default_bank": the user's default bank or None, "nodes": [...]}, with
        the nodes of the sharetree in the order they are displayed.
    """
    # determine which bank/user we're querying
    bank = tree or tree_no_users or to_root

    # the service runs as a different user than the caller, so the caller
    # has to say who or what to show
    if bank is None and user is None:
        raise ValueError("one of user, tree, tree_no_users, to_root is required")

    # if querying a user, get their default bank
    default_bank = None
    if user:
        result = cur.execute(
            "SELECT default_bank FROM association_table WHERE username=? LIMIT 1",
            (user,),
        ).fetchone()
        if result:
            default_bank = result["default_bank"]

    # build the tree structure from the database
    sharetree = _build_sharetree(cur)

    # find the target node(s); a user can have the same name as a bank (e.g.
    # "root"), so only match users when looking for a user
    target_name = user if user else bank
    target_nodes = [
        node
        for node in sharetree.values()
        if node["shortname"] == target_name and (node["isuser"] or not user)
    ]

    if not target_nodes:
        raise ValueError(f'Could not find "{target_name}"')

    display_nodes = []

    # display based on mode
    if to_root is not None or (
        user is not None and tree is None and tree_no_users is None
    ):
        # display from target up to root (for banks with -r or users with -u)
        for target in target_nodes:
            node = target
            path = []
            skip_path = False
            while node["depth"] > 0:
                if exclude and node["shortname"] == exclude:
                    skip_path = True
                path.append(_bank_info_node(node))
                node = sharetree[node["parent"]]
            if skip_path:
                continue
            path.append(_bank_info_node(node))
            path.reverse()
            display_nodes.extend(path)
    elif tree is not None or tree_no_users is not None:
        # display from target down to leaves
        def traverse_down(node, include_users):
            lines = [_bank_info_node(node)]
            for child_name in sorted(node["children"]):
                child = sharetree[f"{node['name']}{child_name}/"]
                if exclude and child["shortname"] == exclude:
                    continue
                if child["isuser"]:
                    if include_users:
                        lines.append(_bank_info_node(child))
                else:
                    lines.extend(traverse_down(child, include_users))
            return lines

        for target in target_nodes:
            display_nodes.extend(traverse_down(target, tree is not None))

    return {"default_bank": default_bank, "nodes": display_nodes}
