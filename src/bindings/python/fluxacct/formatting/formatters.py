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
from fluxacct.jobs.records import JobRecord

JOB_RECORD_FIELDS = [
    "jobid",
    "username",
    "userid",
    "t_submit",
    "t_run",
    "t_inactive",
    "nnodes",
    "project",
    "bank",
    "requested_duration",
    "actual_duration",
    "duration_delta",
]
JOB_RECORD_FLOAT_FIELDS = {
    "t_submit",
    "t_run",
    "t_inactive",
    "requested_duration",
    "actual_duration",
    "duration_delta",
}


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


# helper functions for displaying the rows returned by the flux-accounting
# service; each takes a result {"columns": [...], "rows": [...]}, except
# render_job_records(), which takes {"jobs": [...]}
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


def format_bank_tree(root, nodes, parsable=False):
    """
    Format a bank hierarchy as a tree, optionally delimiting the items in
    each row with a pipe ('|') character.

    Args:
        root: the root bank of the tree, as a dict of bank_table columns.
        nodes: the sub-banks and associations under root, in display order,
            as returned by view_bank().
    """

    def status(node):
        return "true" if node["active"] == 1 else "false"

    # the root line of the hierarchy will not have an indent
    root_usage = round(root["job_usage"], 2)
    if parsable:
        lines = [
            "Bank|Username|Active|RawShares|RawUsage|Fairshare",
            f"{root['bank']}||{status(root)}|{root['shares']}|{root_usage}",
        ]
    else:
        lines = [
            "Bank".ljust(20)
            + "Username".rjust(20)
            + "Active".rjust(20)
            + "RawShares".rjust(20)
            + "RawUsage".rjust(20)
            + "Fairshare".rjust(20),
            str(root["bank"]).ljust(20)
            + "".rjust(20)
            + status(root).rjust(20)
            + str(root["shares"]).rjust(20)
            + str(root_usage).rjust(20),
        ]

    for node in nodes:
        prefix = " " * (node["depth"] + 1)
        is_user = node["type"] == "user"
        if parsable:
            username = node["username"] if is_user else ""
            line = (
                f"{prefix}{node['bank']}|{username}|{status(node)}|"
                f"{node['shares']}|{node['job_usage']}"
            )
            if is_user:
                line += f"|{node['fairshare']}"
        else:
            username = str(node["username"]) if is_user else ""
            line = (
                prefix
                + str(node["bank"]).ljust(20)
                + username.rjust(20 - len(prefix))
                + status(node).rjust(20)
                + str(node["shares"]).rjust(20)
                + str(node["job_usage"]).rjust(20)
            )
            if is_user:
                line += str(node["fairshare"]).rjust(20)
        lines.append(line)
    return "\n".join(lines) + "\n"


def render_view_bank(
    result, bank, tree=False, users=False, parsable=False, format_string=""
):
    """
    Format the result of view-bank, which has a "tree" list of nodes when
    tree is set and a "users" result when users is set: format string >
    tree > bank and users tables > JSON.
    """
    formatter = AccountingFormatter(result["columns"], result["rows"])
    if format_string:
        return formatter.as_format_string(format_string)
    if tree:
        root = dict(zip(result["columns"], result["rows"][0]))
        return format_bank_tree(root, result["tree"], parsable)
    if users:
        if not result["users"]["rows"]:
            return formatter.as_table() + f"\n\nno users under {bank}"
        users_formatter = AccountingFormatter(
            result["users"]["columns"], result["users"]["rows"]
        )
        return formatter.as_table() + "\n\n" + users_formatter.as_table()
    return formatter.as_json()


def render_job_records(result, format_string=""):
    """
    Format the result of view-job-records, a {"jobs": [...]} list of job
    records, with format_string or a table sized to fit the records.
    """
    # "resources" is only in a record if the format string asked for it
    job_records = [JobRecord(**{"resources": None, **job}) for job in result["jobs"]]

    if format_string:
        return JobsFormatter(format_string).build_table(job_records)

    def field_str(record, field):
        val = getattr(record, field)
        if field in JOB_RECORD_FLOAT_FIELDS:
            return f"{val:.2f}"
        return str(val)

    col_widths = {field: len(field) for field in JOB_RECORD_FIELDS}
    for record in job_records:
        for field in JOB_RECORD_FIELDS:
            # make sure length of the field itself doesn't truncate header length
            col_widths[field] = max(col_widths[field], len(field_str(record, field)))

    # build a format string using the computed widths
    parts = []
    for field in JOB_RECORD_FIELDS:
        width = col_widths[field]
        if field in JOB_RECORD_FLOAT_FIELDS:
            parts.append(f"{{{field}:<{width}.2f}}")
        else:
            parts.append(f"{{{field}:<{width}}}")

    return JobsFormatter(" | ".join(parts)).build_table(job_records)


def format_header(rtype, tunit, sizebins):
    """
    Return a formatted header line.

    Args:
        rtype: The resource type.
        tunit: The time unit.
        sizebins: The job size bins.
    """
    if rtype is not None:
        rtype = rtype.replace("by", "", 1)
    else:
        rtype = "association"

    if tunit is None:
        tunit = "sec"

    if len(sizebins) < 2:
        return "{:<26s}        total\n".format(rtype + "(node" + tunit + ")")
    szstr = ""
    for sizebin in sizebins:
        szstr += " {:>13d}+".format(sizebin)
    return "{:<24s}{}\n".format(rtype + "(node" + tunit + ")", szstr)


def format_line(key, values, tunit):
    """
    Return a formatted data line.

    Args:
        key: The prefix of the line.
        values: The job usage in node-seconds for each job size bin.
        tunit: The time unit.
    """
    divisor = 1
    if tunit is not None and tunit == "hour":
        divisor = 60 * 60
    elif tunit is not None and tunit == "min":
        divisor = 60

    datastr = ""
    for value in values:
        datastr += " {:>14.2f}".format(value / divisor)

    return "{:<24s}{}\n".format(key, datastr)


def render_usage_report(result):
    """Format the result of view-usage-report."""
    tunit = result["time_unit"]
    report = format_header(result["report_type"], tunit, result["sizebins"])
    for row in result["rows"]:
        report += format_line(row["key"], row["values"], tunit)
    return report + format_line("TOTAL", result["total"], tunit)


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


def render_bank_info(result, verbose=False, parsable=False, noheader=False):
    """
    Format the result of bank-info, a {"default_bank": ..., "nodes": [...]}
    list of sharetree nodes in display order.
    """
    lines = [] if noheader else [format_bank_info_header(verbose, parsable)]
    for node in result["nodes"]:
        # the service sends nan and inf as strings, which float() converts back
        node = {
            **node,
            **{
                key: float(node[key])
                for key in ("nshares", "usage", "nusage", "fshare")
            },
        }
        lines.append(
            format_bank_info_node(node, result["default_bank"], verbose, parsable)
        )
    return "\n".join(lines)
