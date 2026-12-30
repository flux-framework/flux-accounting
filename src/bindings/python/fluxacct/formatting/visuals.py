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
import shutil
import sys

from fluxacct.database import sql


class RenderBarGraph:
    """A class for displaying a horizontal bar graph."""

    def __init__(self, columns, rows, label_fn, bar_char="█", fallback_char="#"):
        """
        Initialize the graph renderer.

        Parameters:
            columns: The names of the columns of the data; the bars show the
                job_usage column.
            rows: The rows of data, each a sequence of values in column order.
            label_fn: A function that returns the label of a row, passed as a
                dict of column names to values.
            bar_char: The primary character to draw the bars (default: block char).
            fallback_char: A fallback ASCII character if primary char can't be encoded in
                the terminal.
        """
        self.rows = [dict(zip(columns, row)) for row in rows]
        self.label_fn = label_fn
        self.bar_char = bar_char
        self.fallback_char = fallback_char

    def _bar_char(self):
        """Return the appropriate bar character based on terminal encoding support."""
        encoding = sys.stdout.encoding or "utf-8"
        try:
            self.bar_char.encode(encoding)
            return self.bar_char
        except (UnicodeEncodeError, TypeError):
            return self.fallback_char

    def draw(self):
        if not self.rows:
            return "no data to display"

        labels = [self.label_fn(row) for row in self.rows]
        values = [row["job_usage"] for row in self.rows]

        term_width = shutil.get_terminal_size().columns
        # max width for the labels on y-axis
        max_label = max(len(lbl) for lbl in labels)
        reserved = max_label + 10 + max(len(f"{v:.2f}") for v in values)
        max_bar = max(term_width - reserved, 10)
        scale = 0 if max(values) == 0 else max_bar / max(values)

        char = self._bar_char()
        lines = []
        for lbl, val in zip(labels, values):
            bar_len = int(val * scale)
            bar_character = char * bar_len
            lines.append(f"{lbl:<{max_label}} | {bar_character:<{max_bar}} {val: .2f}")
        return "\n".join(lines)


def show_usage(conn, table, limit=10):
    """
    Get the job usage data of either associations or banks, in descending order
    by job_usage.

    Args:
        conn: The SQLite Connection object.
        table: The name of the table to pull job usage data from.
        limit: The max number of rows to return.

    Returns:
        the job usage data as {"columns": [...], "rows": [...]}.
    """
    cur = conn.cursor()
    if table == "associations":
        cur.execute(
            "SELECT username,bank,job_usage FROM association_table "
            "ORDER BY job_usage DESC LIMIT ?",
            (limit,),
        )
    else:
        cur.execute(
            "SELECT bank,job_usage FROM bank_table WHERE parent_bank != '' "
            "ORDER BY job_usage DESC LIMIT ?",
            (limit,),
        )
    return sql.query_result(cur)


def render_show_usage(result, table):
    """
    Create a horizontal bar graph of the job usage data returned by show_usage().
    """
    if table == "associations":
        return RenderBarGraph(
            result["columns"],
            result["rows"],
            lambda row: f"{row['username']} / {row['bank']}",
        ).draw()

    return RenderBarGraph(
        result["columns"], result["rows"], lambda row: row["bank"]
    ).draw()
