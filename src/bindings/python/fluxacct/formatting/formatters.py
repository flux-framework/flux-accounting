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
import math
import string

import flux.util
import fluxacct.util as u


class AccountingFormatter:
    def __init__(self, column_names, rows):
        """
        Initialize an AccountingFormatter object with the results of a query.

        Args:
            column_names: the names of the columns.
            rows: the rows of data, each a sequence of values in column order.
        """
        self.column_names = list(column_names)
        self.rows = rows
        self.cursor = None

    @classmethod
    def from_cursor(cls, cursor, error_msg="no results found in query"):
        """
        Initialize a formatter with the results of a query in a SQLite cursor.
        Temporary, until every command gets its data from the service.

        Raises:
            ValueError: the query did not fetch any results.
        """
        formatter = cls(
            [description[0] for description in cursor.description], cursor.fetchall()
        )
        if not formatter.rows:
            # the SQL query didn't fetch any results; raise an Exception
            raise ValueError(error_msg)
        formatter.cursor = cursor
        return formatter

    def _transform_row(self, row):
        """Transform display values in a row before formatting."""
        transformed = []
        for col_name, value in zip(self.column_names, row):
            if col_name == "active":
                transformed.append("true" if value == 1 else "false")
            else:
                transformed.append(u.format_value(value))
        return transformed

    def get_column_names(self):
        """
        Return the column names from the query result.

        Returns:
            list: list of column names.
        """
        return self.column_names

    def get_rows(self):
        """
        Return all rows fetched by the cursor.

        Returns:
            list: list of tuples representing rows of data.
        """
        return [tuple(u.format_value(v) for v in row) for row in self.rows]

    def as_table(self):
        """
        Format a SQL query in table format.

        Returns:
            table: the data from the query formatted as a table.
        """
        transformed_rows = [self._transform_row(row) for row in self.rows]

        col_widths = [
            max(
                len(str(value))
                for value in [col] + [row[i] for row in transformed_rows]
            )
            for i, col in enumerate(self.column_names)
        ]

        # format a row of data
        def format_row(row):
            return " | ".join(
                f"{str(value).ljust(col_widths[i])}" for i, value in enumerate(row)
            )

        header = format_row(self.column_names)
        separator = "-+-".join(["-" * width for width in col_widths])
        data_rows = "\n".join([format_row(row) for row in transformed_rows])

        table = f"{header}\n{separator}\n{data_rows}"

        return table

    def as_json(self):
        """
        Format a SQL query in JSON format.

        Returns:
            json_string: the data from the query formatted as a JSON string.
        """
        col_names = self.column_names

        # create a list of dictionaries, one for each row
        table_data = [
            {col_names[i]: u.format_value(row[i]) for i in range(len(col_names))}
            for row in self.rows
        ]

        # convert the list of dictionaries to a JSON string
        json_string = json.dumps(table_data, indent=2)

        return json_string

    def as_format_string(self, format_string):
        """
        Return the output as a formatted string with the results of the query.

        Args:
            format_string (str): A format string defining how each row should be
                formatted. Column names should be used as placeholders.

        Returns:
            str: A formatted string containing the query results, including column headers.
        """
        try:
            header = format_string.format(
                **dict(zip(self.column_names, self.column_names))
            )
            formatted_rows = [
                format_string.format(**dict(zip(self.column_names, row)))
                for row in self.rows
            ]

            return "\n".join([header] + formatted_rows)
        except KeyError as exc:
            # one of the column names in the format string is invalid; raise ValueError
            raise ValueError(
                f"Invalid column name in format string: {exc.args[0]}."
                + f"\nAvailable columns: {','.join(self.column_names)}"
            )


class BankFormatter(AccountingFormatter):
    """
    Subclass of AccountingFormatter that includes additional methods for printing
    out banks/sub-banks in a hierarchical format and lists of users under banks.
    """

    def _iterate_hierarchy(
        self, bank, fmt_bank, fmt_user, indent="", concise=False, active=False
    ):
        """
        Internal generator to traverse banks and yield formatted lines.
        """
        # fetch direct sub banks
        self.cursor.execute(
            "SELECT bank,active,shares,job_usage FROM bank_table WHERE parent_bank=?",
            (bank,),
        )
        sub_banks = self.cursor.fetchall()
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
            self.cursor.execute(
                select_stmt,
                (bank,),
            )
            for user in self.cursor.fetchall():
                yield fmt_user(bank, user, indent)
        else:
            for sub_bank in sub_banks:
                yield fmt_bank(sub_bank, indent)
                yield from self._iterate_hierarchy(
                    sub_bank["bank"], fmt_bank, fmt_user, indent + " ", concise, active
                )

    def as_tree(self, concise, active):
        """
        Format the flux-accounting bank hierarchy in tree format. The bank passed
        into the query will serve as the root of the tree.

        Returns:
            hierarchy: the hierarchy of banks in bank_table with the passed-in bank
                as the root of the tree.
        """
        # header for hierarchy string
        header = (
            "Bank".ljust(20)
            + "Username".rjust(20)
            + "Active".rjust(20)
            + "RawShares".rjust(20)
            + "RawUsage".rjust(20)
            + "Fairshare".rjust(20)
        )

        # the root line of the hierarchy will not have an indent
        root_bank = self.rows[0]
        root_bank_status = "true" if root_bank["active"] == 1 else "false"
        root_line = (
            str(root_bank["bank"]).ljust(20)
            + "".rjust(20)
            + str(root_bank_status).rjust(20)
            + str(root_bank["shares"]).rjust(20)
            + str(round(root_bank["job_usage"], 2)).rjust(20)
        )

        def fmt_bank(row, indent):
            prefix = indent + " "
            bank_status = "true" if row["active"] == 1 else "false"
            return (
                prefix
                + str(row["bank"]).ljust(20)
                + "".rjust(20 - (len(prefix)))
                + str(bank_status).rjust(20)
                + str(row["shares"]).rjust(20)
                + str(row["job_usage"]).rjust(20)
            )

        def fmt_user(bank, user, indent):
            prefix = indent + " "
            user_status = "true" if user["active"] == 1 else "false"
            return (
                prefix
                + bank.ljust(20)
                + str(user["username"]).rjust(20 - len(prefix))
                + str(user_status).rjust(20)
                + str(user["shares"]).rjust(20)
                + str(user["job_usage"]).rjust(20)
                + str(user["fairshare"]).rjust(20)
            )

        lines = [header, root_line]
        lines.extend(
            self._iterate_hierarchy(
                root_bank["bank"], fmt_bank, fmt_user, "", concise, active
            )
        )
        return "\n".join(lines) + "\n"

    def as_parsable_tree(self, bank, concise, active):
        """
        Format the flux-accounting bank hierarchy in a parsable tree format starting with
        the bank passed in serving as the root of the tree. Delimit the items in each row
        with a pipe ('|') character.

        Returns:
            hierarchy: a string representing the hierarchy of banks in the
                flux-accounting DB as a parsable tree.
        """
        # header for hierarchy string
        header = "Bank|Username|Active|RawShares|RawUsage|Fairshare"

        # the root line of the hierarchy will not have an indent
        root_bank = self.rows[0]
        root_bank_status = "true" if root_bank["active"] == 1 else "false"
        root_line = (
            f"{root_bank['bank']}||{root_bank_status}|{root_bank['shares']}|"
            f"{str(round(root_bank['job_usage'], 2))}"
        )

        def fmt_bank(row, indent):
            prefix = indent + " "
            bank_status = "true" if row["active"] == 1 else "false"
            return f"{prefix}{row['bank']}||{bank_status}|{row['shares']}|{row['job_usage']}"

        def fmt_user(bank, user, indent):
            prefix = indent + " "
            user_status = "true" if user["active"] == 1 else "false"
            return (
                f"{prefix}{bank}|{user['username']}|{user_status}|{user['shares']}|"
                f"{user['job_usage']}|{user['fairshare']}"
            )

        lines = [header, root_line]
        lines.extend(
            self._iterate_hierarchy(
                root_bank["bank"], fmt_bank, fmt_user, "", concise, active
            )
        )
        return "\n".join(lines) + "\n"

    def with_users(self, bank, concise, active):
        """
        Print basic information for all of the users under a given bank in table
        format.

        Returns:
            info: the information for both the bank and basic information for all
                users under that bank.
        """
        try:
            info = self.as_table()

            select_stmt = (
                "SELECT username,active,default_bank,shares,job_usage,fairshare "
                "FROM association_table WHERE bank=?"
            )
            if concise:
                select_stmt += " AND job_usage > 0"
            if active:
                select_stmt += " AND active=1"
            self.cursor.execute(
                select_stmt,
                (bank,),
            )

            formatter = AccountingFormatter.from_cursor(self.cursor)
            info += "\n\n" + formatter.as_table()
            return info
        except ValueError:
            return info + f"\n\nno users under {bank}"


class AssociationFormatter(AccountingFormatter):
    """
    Subclass of AccountingFormatter, specific to associations in the flux-accounting
    database.
    """

    @classmethod
    def from_cursor(cls, cursor, username):
        """
        Initialize an AssociationFormatter object with a SQLite cursor.

        Args:
            cursor: a SQLite Cursor object that has the results of a SQL query.
            username: the username of the association.
        """
        formatter = super().from_cursor(
            cursor, error_msg=f"user {username} not found in association_table"
        )
        formatter.username = username
        return formatter

    def list_banks(self):
        """
        Return all of the banks that the user belongs to with each bank
        on its own line.
        """
        self.cursor.execute(
            "SELECT bank FROM association_table WHERE username=?", (self.username,)
        )
        result = self.cursor.fetchall()
        banks = ""
        for bank in result:
            banks += f"{str(bank['bank'])}\n"

        return banks


class JobsFormatter(flux.util.OutputFormat):
    """
    Store a parsed version of an output format string for JobRecord objects,
    allowing the fields to iterated without modifiers, building
    a new format suitable for headers display, etc...
    """

    # mapping of legal format fields and their header names
    headings = {
        "userid": "userid",
        "username": "username",
        "jobid": "jobid",
        "t_submit": "t_submit",
        "t_run": "t_run",
        "t_inactive": "t_inactive",
        "nnodes": "nnodes",
        "resources": "resources",
        "project": "project",
        "bank": "bank",
        "requested_duration": "requested_duration",
        "actual_duration": "actual_duration",
        "duration_delta": "duration_delta",
        "jobid.dec": "jobid.dec",
        "jobid.hex": "jobid.hex",
        "jobid.dothex": "jobid.dothex",
        "jobid.kvs": "jobid.kvs",
        "jobid.words": "jobid.words",
        "jobid.emoji": "jobid.emoji",
        "jobid.f58plain": "jobid.f58plain",
        "jobid.f58": "jobid.f58",
    }

    def __init__(self, fmt, headings=None):
        """
        Parse the input format fmt with string.Formatter.
        Save off the fields and list of format tokens for later use,
        (converting None to "" in the process)

        Throws an exception if any format fields do not match the allowed
        list of headings above.

        Special case for annotations, which may be arbitrary
        creations of scheduler or user.
        """
        format_list = string.Formatter().parse(fmt)
        for _, field, _, _ in format_list:
            if field and field in self.headings:
                self.headings[field] = field
        super().__init__(fmt)

    def build_table(self, items):
        """
        Handle constructing a table of job records with the current format.

        Sort items via any sort keys as set by set_sort_keys() or
        via a ``sort:`` prefix in the supplied format.

        Args:
            items (iterable): list of items to format
        """
        # preprocess original format by processing with filter():
        newfmt = self.filter(items)
        # create new instance of the current class from filtered format:
        formatter = type(self)(newfmt, headings=self.headings)

        items = self.sort_items(items)

        output_str = f"{formatter.header()}\n"
        for item in items:
            line = formatter.format(item)
            if not line or line.isspace():
                continue
            try:
                output_str += f"{line}\n"
            except UnicodeEncodeError:
                output_str += (
                    f"{line.encode('utf-8', errors='surrogateescape').decode()}"
                )

        return output_str


class QueueFormatter(AccountingFormatter):
    """
    Subclass of AccountingFormatter that includes a custom error message in the
    case where a queue does not exist in the queue_table.
    """

    @classmethod
    def from_cursor(cls, cursor, queue_name):
        """
        Initialize a QueueFormatter object with a SQLite cursor.
        Args:
            cursor: a SQLite Cursor object that has the results of a SQL query.
            queue_name: the name of the queue.
        """
        return super().from_cursor(
            cursor, error_msg=f"queue {queue_name} not found in queue_table"
        )


class ProjectFormatter(AccountingFormatter):
    """
    Subclass of AccountingFormatter that includes a custom error message in the
    case where a project does not exist in the project_table.
    """

    @classmethod
    def from_cursor(cls, cursor, project_name):
        """
        Initialize a ProjectFormatter object with a SQLite cursor.
        Args:
            cursor: a SQLite Cursor object that has the results of a SQL query.
            project: the name of the project.
        """
        return super().from_cursor(
            cursor, error_msg=f"project {project_name} not found in project_table"
        )


class PriorityFactorFormatter(AccountingFormatter):
    """
    Subclass of AccountingFormatter that includes a custom error message in the
    case where a factor does not exist in the priority_factor_weight_table.
    """

    @classmethod
    def from_cursor(cls, cursor, factor):
        """
        Initialize a PriorityFactorFormatter object with a SQLite cursor.
        Args:
            cursor: a SQLite Cursor object that has the results of a SQL query.
            factor: the name of the priority factor.
        """
        return super().from_cursor(
            cursor,
            error_msg=f"factor {factor} not found in priority_factor_weight_table",
        )


class KeyValueFormatter(AccountingFormatter):
    """
    Subclass of AccountingFormatter that includes a custom error message in the
    case where a key-value pair does not exist in config_table.
    """

    @classmethod
    def from_cursor(cls, cursor, key):
        """
        Initialize a KeyValueFormatter object with a SQLite cursor.
        Args:
            cursor: a SQLite Cursor object that has the results of a SQL query.
            key: the key of the key-value pair.
        """
        return super().from_cursor(
            cursor,
            error_msg=f"key {key} not found in config_table",
        )


# helper functions for displaying the rows returned by the flux-accounting
# service; each takes a result {"columns": [...], "rows": [...]}
def render_rows(result, json_fmt=False, format_string=""):
    """Format the rows of a list-* command: format string > JSON > table."""
    formatter = AccountingFormatter(result["columns"], result["rows"])
    if format_string:
        return formatter.as_format_string(format_string)
    if json_fmt:
        return formatter.as_json()
    return formatter.as_table()


def render_view_rows(result, parsable=False, format_string=""):
    """Format the rows of a view-* command: format string > table > JSON."""
    formatter = AccountingFormatter(result["columns"], result["rows"])
    if format_string:
        return formatter.as_format_string(format_string)
    if parsable:
        return formatter.as_table()
    return formatter.as_json()


def render_view_user(result, parsable=False, list_banks=False, format_string=""):
    """
    Format the result of view-user, which has a "banks" list of all of the
    user's banks when list_banks is set.
    """
    if list_banks and not format_string:
        return "".join(f"{bank}\n" for bank in result["banks"])
    return render_view_rows(result, parsable, format_string)


# general helper functions for displaying rows in the bank-info command
def format_bank_info_header(verbose, parsable):
    """Format the header line for bank_info output."""
    if verbose:
        if parsable:
            return "Name|Shares|Norm_Shares|Usage|Norm_Usage|Norm_FS|Type"
        return (
            f"{'Name':20s} {'Shares':>10s} {'Norm Shares':>12s} "
            f"{'Usage':>13s} {'Norm Usage':>12s} {'Level FS':>10s} {'Type':>5s}"
        )
    if parsable:
        return "Name|Shares|Norm_Shares|Norm_Usage|Norm_FS"
    return (
        f"{'Name':20s} {'Shares':>10s} {'Norm Shares':>12s} "
        f"{'Norm Usage':>12s} {'Level FS':>10s}"
    )


def format_bank_info_node(node, default_bank, verbose, parsable):
    """Format a single node for bank_info output."""
    dname = " " * node["depth"] + node["shortname"]
    if node["isuser"]:
        dname = " " + dname
        typestr = "User"
    else:
        typestr = "Bank"
        if default_bank == node["shortname"]:
            dname += "*"

    fsstr = "--" if math.isnan(node["fshare"]) else f"{node['fshare']:.3f}"

    if verbose:
        if parsable:
            return (
                f"{dname}|{node['shares']}|{node['nshares']:.6f}|{node['usage']:.1f}|"
                f"{node['nusage']:.6f}|{node['fshare']:.6f}|{typestr}"
            )
        return (
            f"{dname:20s} {node['shares']:10d} {node['nshares']:12.6f} "
            f"{node['usage']:13.1f} {node['nusage']:12.6f} {fsstr:>10s} {typestr:>5s}"
        )
    if parsable:
        return f"{dname}|{node['shares']}|{node['nshares']:.6f}|{node['nusage']:.6f}|{fsstr}"
    return (
        f"{dname:20s} {node['shares']:10d} {node['nshares']:12.6f} "
        f"{node['nusage']:12.6f} {fsstr:>10s}"
    )
