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
import argparse
import os
import pwd
import math
import logging
import functools
import contextlib

import fluxacct

try:
    import tomllib  # novermin
except ModuleNotFoundError:
    # tomllib was added to the standard library in Python 3.11; fall back
    # to the tomli vendored by flux-core
    from flux.utils import tomli as tomllib

import flux.util

# The argument parser of the flux-accounting commands. With flux-core
# 0.93.0 or later, FluxArgumentParser describes the command line for
# shell completion.
#
# Unlike other flux commands, the flux-accounting commands accept
# abbreviated long options, as they did before they used
# FluxArgumentParser, so each command passes allow_abbrev=True when it
# makes its parser. FluxArgumentParser passes the setting on to parsers
# made with add_subparsers().add_parser() only in a flux-core that has
# that feature. With an older flux-core, the flux account subcommands do
# not accept abbreviated options, which is accepted, since
# flux-accounting is upgraded together with flux-core.
try:
    from flux.cli.argparse import FluxArgumentParser

    ArgumentParser = FluxArgumentParser
except ImportError:
    # flux-core before 0.88.0
    ArgumentParser = argparse.ArgumentParser

from flux.constants import FLUX_USERID_UNKNOWN
from flux.util import parse_datetime
from flux.job.JobID import JobID

INTEGER_MAX = 2147483647


def load_toml(path):
    """
    Parse the TOML file at path and return its contents as a dictionary.

    Args:
        path: the path to a TOML file.

    Raises:
        ValueError: the file is not valid TOML.
        OSError: the file cannot be opened.
    """
    with open(path, "rb") as toml_file:
        try:
            return tomllib.load(toml_file)
        except tomllib.TOMLDecodeError as exc:
            raise ValueError(f"{path}: {exc}") from exc


def parse_fsd(value, key="duration"):
    """
    Parse a duration expressed in Flux Standard Duration (see RFC 23) or a
    number of seconds and convert it to a number of seconds, preserving
    integer values where possible.

    Args:
        value: the duration to parse.
        key: a name for the value used in error messages.

    Raises:
        ValueError: the value is not a valid, positive, finite Flux
            Standard Duration.
    """
    try:
        seconds = flux.util.parse_fsd(str(value))
    except ValueError as exc:
        raise ValueError(f"{key} is not a valid Flux Standard Duration") from exc
    if math.isinf(seconds) or seconds <= 0:
        raise ValueError(f"{key} must be a positive, finite duration")
    return int(seconds) if float(seconds).is_integer() else seconds


def get_uid(username):
    """
    Get the userid for a given username. If the userid cannot be found, just return
    the username.

    Args:
        username: The username.
    """
    try:
        return pwd.getpwnam(username).pw_uid
    except KeyError:
        return FLUX_USERID_UNKNOWN


def get_username(userid):
    """
    Get the username for a given userid. If the username cannot be found, just return
    the userid as a string.
    """
    try:
        return pwd.getpwuid(userid).pw_name
    except KeyError:
        return str(userid)


def default_bank_info_target(user, tree, tree_no_users, to_root):
    """
    Return the user to show in bank-info: the user running the command if no
    user or bank is given, or else user unchanged.
    """
    if user is None and tree is None and tree_no_users is None and to_root is None:
        return get_username(os.getuid())
    return user


def parse_timestamp(timestamp):
    """
    Parse a human-readable timestamp or numeric seconds-since-epoch value.

    Returns:
        a seconds-since-epoch timestamp

    Raises:
        ValueError: the timestamp is empty, invalid, or non-finite
    """
    if timestamp is None or (isinstance(timestamp, str) and not timestamp.strip()):
        raise ValueError(f"{timestamp!r} is not a valid timestamp")

    text = str(timestamp).strip()
    parsed_timestamp = None

    # flux-core reserves a string of exactly eight digits for an ISO 8601
    # basic-format date (YYYYMMDD), so never treat one as a raw
    # seconds-since-epoch value; a numeric (int/float) value is always an epoch
    is_basic_date = isinstance(timestamp, str) and len(text) == 8 and text.isdecimal()
    if not is_basic_date:
        try:
            parsed_timestamp = float(timestamp)
        except (TypeError, ValueError, OverflowError):
            pass

    if parsed_timestamp is None:
        try:
            parsed_timestamp = parse_datetime(text).timestamp()
        except (OSError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"{timestamp!r} is not a valid timestamp") from exc

    if not math.isfinite(parsed_timestamp):
        raise ValueError(f"{timestamp!r} is not a valid timestamp")

    if parsed_timestamp.is_integer():
        return int(parsed_timestamp)
    return parsed_timestamp


def format_value(val):
    """
    Replace a max value in the database with a string.

    Args:
        val: the value being evaluated
    """
    if val == INTEGER_MAX:
        return "unlimited"
    return val


def config_logging(verbosity, logger):
    """
    Configure the logging level for a logger.

    Args:
        verbosity: the level of verbosity to set the logger to.
        logger: the logger object.
    """
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s: %(levelname)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    log_level = logging.WARNING
    if verbosity > 0:
        log_level = logging.INFO
    if verbosity > 1:
        log_level = logging.DEBUG
    logger.setLevel(log_level)
    # also set level on fluxacct package
    logging.getLogger(fluxacct.__name__).setLevel(log_level)


def with_cursor(func):
    """
    Decorator that automatically manages a Cursor object's lifecycle.

    The decorated function should take the Cursor object as its first parameter
    after the Connection object.
    """

    @functools.wraps(func)
    def wrapper(conn, *args, **kwargs):
        with contextlib.closing(conn.cursor()) as cur:
            return func(conn, cur, *args, **kwargs)

    return wrapper


def update_parent_bank_usage(cur, bank):
    """
    Recursively update the job_usage for a bank's parent banks up to the root.

    Call this after updating a bank's job_usage. The caller owns the transaction.

    Args:
        cur: The SQLite Cursor object.
        bank: The name of the bank whose parents need updating.
    """
    cur.execute("SELECT parent_bank FROM bank_table WHERE bank=?", (bank,))
    result = cur.fetchone()

    if result is None:
        return

    parent_bank = result[0]

    if parent_bank == "":
        # reached the root bank (no parent); stop recursion
        return

    # calculate the total usage of all sub-banks under the parent
    cur.execute(
        "SELECT SUM(job_usage) FROM bank_table WHERE parent_bank=?", (parent_bank,)
    )
    total_usage = cur.fetchone()[0] or 0.0

    # update the parent bank's usage
    cur.execute(
        "UPDATE bank_table SET job_usage=? WHERE bank=?", (total_usage, parent_bank)
    )
    # recursively update the parent's parent
    update_parent_bank_usage(cur, parent_bank)


class JobIDFormat:
    """
    Wrapper around flux.job.JobID that allows for the specification of a specific format
    for the jobid field.
    """

    def __init__(self, jobid, jobid_format="f58"):
        self._jobid = JobID(jobid)
        self.jobid_format = (jobid_format or "f58").lower()

    def __getattr__(self, name):
        return getattr(self._jobid, name)

    def __str__(self):
        return getattr(self._jobid, self.jobid_format)

    def __format__(self, spec):
        return format(str(self), spec)
