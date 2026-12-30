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
import sys
import logging
import subprocess

import flux
from flux.constants import FLUX_USERID_UNKNOWN
from fluxacct.database import create as c
from fluxacct.database import paths, schema
from fluxacct.formatting import formatters as fmt
from fluxacct.formatting import visuals as vis
from fluxacct.policy import priorities as prio
from fluxacct.util import ArgumentParser, INTEGER_MAX, default_bank_info_target


def add_path_arg(parser):
    parser.add_argument(
        "-p", "--path", dest="path", help="specify location of database file"
    )


def add_view_user_arg(subparsers):
    subparser_view_user = subparsers.add_parser(
        "view-user",
        help="view a user's information in the accounting database",
        formatter_class=flux.util.help_formatter(),
    )
    subparser_view_user.set_defaults(func="view_user")
    subparser_view_user.add_argument("username", help="username", metavar=("USERNAME"))
    subparser_view_user.add_argument(
        "--parsable",
        action="store_const",
        const=True,
        help="print all information of an association on one line",
        metavar="PARSABLE",
    )
    subparser_view_user.add_argument(
        "--list-banks",
        action="store_const",
        const=True,
        help="list all of the banks a user belongs to",
        metavar="LIST_BANKS",
    )
    subparser_view_user.add_argument(
        "-o",
        "--format",
        type=str,
        default="",
        help="Specify output format using Python's string format syntax.",
        metavar="FORMAT",
    )
    group = subparser_view_user.add_mutually_exclusive_group()
    group.add_argument(
        "--fields",
        type=str,
        help="list of fields to include in JSON output",
        default=None,
        metavar=(
            "CREATION_TIME,MOD_TIME,ACTIVE,USERNAME,USERID,BANK,DEFAULT_BANK,"
            "SHARES,JOB_USAGE,FAIRSHARE,MAX_RUNNING_JOBS,MAX_ACTIVE_JOBS,MAX_NODES,"
            "MAX_CORES,QUEUES,PROJECTS,DEFAULT_PROJECT,MAX_SCHED_JOBS"
        ),
    )
    group.add_argument(
        "-J",
        "--job-usage",
        action="store_const",
        const=True,
        help="display breakdown of an association's historical job usage",
    )


def add_list_users_arg(subparsers):
    subparser_list_users = subparsers.add_parser(
        "list-users",
        help="list all associations in association_table",
        formatter_class=flux.util.help_formatter(),
    )
    subparser_list_users.set_defaults(func="list_users")
    subparser_list_users.add_argument(
        "-f",
        "--fields",
        type=str,
        help="list of fields to include in output",
        default=None,
        metavar=f"{','.join(schema.ASSOCIATION_TABLE)}",
    )
    subparser_list_users.add_argument(
        "-j",
        "--json",
        action="store_const",
        const=True,
        help="print output in JSON format",
    )
    subparser_list_users.add_argument(
        "-o",
        "--format",
        type=str,
        default="",
        help="Specify output format using Python's string format syntax.",
        metavar="FORMAT",
    )
    subparser_list_users.add_argument(
        "--active",
        help="list associations with this active status (1 or 0)",
        metavar="ACTIVE_STATUS",
    )
    subparser_list_users.add_argument(
        "-B",
        "--bank",
        help="list associations in these banks",
        metavar="BANK,...",
    )
    subparser_list_users.add_argument(
        "--shares",
        help="list associations with these shares",
        metavar="SHARES",
    )
    subparser_list_users.add_argument(
        "--max-running-jobs",
        help="list associations with this max running jobs limit",
        metavar="MAX_RUNNING_JOBS",
    )
    subparser_list_users.add_argument(
        "--max-active-jobs",
        help="list associations with this max active jobs limit",
        metavar="MAX_ACTIVE_JOBS",
    )
    subparser_list_users.add_argument(
        "-N",
        "--max-nodes",
        help="list associations with this max nodes limit",
        metavar="MAX_NODES",
    )
    subparser_list_users.add_argument(
        "-c",
        "--max-cores",
        help="list associations with this max cores limit",
        metavar="MAX_CORES",
    )
    subparser_list_users.add_argument(
        "-q",
        "--queues",
        help="list associations with access to these queues",
        metavar="QUEUE,...",
    )
    subparser_list_users.add_argument(
        "-P",
        "--projects",
        help="list associations with access to these projects",
        metavar="PROJECT,...",
    )
    subparser_list_users.add_argument(
        "--default-project",
        help="list associations with this default project",
        metavar="PROJECT",
    )
    subparser_list_users.add_argument(
        "--max-sched-jobs",
        help="list associations with this max SCHED jobs limit",
        metavar="MAX_SCHED_JOBS",
    )


def add_add_user_arg(subparsers):
    subparser_add_user = subparsers.add_parser(
        "add-user",
        help="add a user to the accounting database",
        formatter_class=flux.util.help_formatter(),
    )
    subparser_add_user.set_defaults(func="add_user")
    subparser_add_user.add_argument(
        "-u",
        "--username",
        help="username",
        metavar="USERNAME",
        required=True,
    )
    subparser_add_user.add_argument(
        "-i",
        "--userid",
        help="userid",
        default=FLUX_USERID_UNKNOWN,
        metavar="USERID",
    )
    subparser_add_user.add_argument(
        "-B",
        "--bank",
        help="bank to charge jobs against",
        metavar="BANK",
        required=True,
    )
    subparser_add_user.add_argument(
        "--shares",
        help="shares",
        default=1,
        metavar="SHARES",
    )
    subparser_add_user.add_argument(
        "--fairshare",
        help="fairshare",
        type=float,
        default=0.5,
        metavar="FAIRSHARE",
    )
    subparser_add_user.add_argument(
        "--max-running-jobs",
        help="max number of jobs that can be running at the same time",
        default=5,
        metavar="MAX_RUNNING_JOBS",
    )
    subparser_add_user.add_argument(
        "--max-active-jobs",
        help="max number of both pending and running jobs",
        default=7,
        metavar="MAX_ACTIVE_JOBS",
    )
    subparser_add_user.add_argument(
        "-N",
        "--max-nodes",
        help="max number of nodes a user can have across all of their running jobs",
        default=INTEGER_MAX,
        metavar="MAX_NODES",
    )
    subparser_add_user.add_argument(
        "-c",
        "--max-cores",
        help="max number of cores a user can have across all of their running jobs",
        default=INTEGER_MAX,
        metavar="MAX_CORES",
    )
    subparser_add_user.add_argument(
        "-q",
        "--queues",
        help="queues the user is allowed to run jobs in",
        default="",
        metavar="QUEUE,...",
    )
    subparser_add_user.add_argument(
        "-P",
        "--projects",
        help="projects the user is allowed to submit jobs under",
        default="*",
        metavar="PROJECT,...",
    )
    subparser_add_user.add_argument(
        "--default-project",
        help="the default project for the association to submit jobs under",
        default=None,
        metavar="PROJECT",
    )
    subparser_add_user.add_argument(
        "--max-sched-jobs",
        help="max number of jobs in SCHED state the user can have at any given time",
        default=INTEGER_MAX,
        metavar="NJOBS",
    )


def add_delete_user_arg(subparsers):
    subparser_delete_user = subparsers.add_parser(
        "delete-user",
        help="remove a user from the accounting database",
        formatter_class=flux.util.help_formatter(),
    )
    subparser_delete_user.set_defaults(func="delete_user")
    subparser_delete_user.add_argument(
        "username", help="username", metavar=("USERNAME")
    )
    subparser_delete_user.add_argument("bank", help="bank", metavar=("BANK"))
    subparser_delete_user.add_argument(
        "--force",
        action="store_const",
        const=True,
        default=False,
        help=(
            "actually remove user from association_table (WARNING: removing a row from "
            "the association_table can affect a bank and its users' fair-share value; "
            "proceed with caution)"
        ),
    )


def add_edit_user_arg(subparsers):
    subparser_edit_user = subparsers.add_parser(
        "edit-user",
        help="edit a user's value",
        formatter_class=flux.util.help_formatter(),
    )
    subparser_edit_user.set_defaults(func="edit_user")
    subparser_edit_user.add_argument(
        "username",
        help="username",
        metavar="USERNAME",
    )
    subparser_edit_user.add_argument(
        "-B",
        "--bank",
        help=(
            "specify under which bank to make this change; if not specified,"
            " the edit will be applied across all of the user's accounts"
        ),
        default=None,
        metavar="BANK",
    )
    subparser_edit_user.add_argument(
        "-i",
        "--userid",
        help="userid of the association",
        default=None,
        metavar="USERID",
    )
    subparser_edit_user.add_argument(
        "--default-bank",
        help="default bank",
        default=None,
        metavar="BANK",
    )
    subparser_edit_user.add_argument(
        "--shares",
        help="shares",
        default=None,
        metavar="SHARES",
    )
    subparser_edit_user.add_argument(
        "--fairshare",
        help="fairshare",
        default=None,
        metavar="SHARES",
    )
    subparser_edit_user.add_argument(
        "--max-running-jobs",
        help="max number of jobs that can be running at the same time",
        default=None,
        metavar="MAX_RUNNING_JOBS",
    )
    subparser_edit_user.add_argument(
        "--max-active-jobs",
        help="max number of both pending and running jobs",
        default=None,
        metavar="MAX_ACTIVE_JOBS",
    )
    subparser_edit_user.add_argument(
        "-N",
        "--max-nodes",
        help="max number of nodes a user can have across all of their running jobs",
        default=None,
        metavar="MAX_NODES",
    )
    subparser_edit_user.add_argument(
        "-c",
        "--max-cores",
        help="max number of cores a user can have across all of their running jobs",
        default=None,
        metavar="MAX_CORES",
    )
    subparser_edit_user.add_argument(
        "-q",
        "--queues",
        help="queues the user is allowed to run jobs in",
        default=None,
        metavar="QUEUE,...",
    )
    subparser_edit_user.add_argument(
        "--add-queue",
        help="add a queue to the user's existing queues",
        default=None,
        metavar="QUEUE",
    )
    subparser_edit_user.add_argument(
        "--delete-queue",
        help="remove a queue from the user's existing queues",
        default=None,
        metavar="QUEUE",
    )
    subparser_edit_user.add_argument(
        "-P",
        "--projects",
        help="projects the user is allowed to submit jobs under",
        default=None,
        metavar="PROJECT,...",
    )
    subparser_edit_user.add_argument(
        "--default-project",
        help="default projects the user submits jobs under when no project is specified",
        default=None,
        metavar="PROJECT",
    )
    subparser_edit_user.add_argument(
        "--max-sched-jobs",
        help="max number of jobs in SCHED state the user can have at any given time",
        default=None,
        metavar="NJOBS",
    )


def add_edit_all_users_arg(subparsers):
    subparser_edit_all_users = subparsers.add_parser(
        "edit-all-users",
        help="edit an attribute for every row in association_table",
        formatter_class=flux.util.help_formatter(),
    )
    subparser_edit_all_users.set_defaults(func="edit_all_users")
    subparser_edit_all_users.add_argument(
        "--bank",
        help="bank to charge jobs against",
        default=None,
        metavar="BANK",
    )
    subparser_edit_all_users.add_argument(
        "--default-bank",
        help="default bank",
        default=None,
        metavar="BANK",
    )
    subparser_edit_all_users.add_argument(
        "--shares",
        help="shares",
        default=None,
        metavar="SHARES",
    )
    subparser_edit_all_users.add_argument(
        "--fairshare",
        help="fairshare",
        default=None,
        metavar="SHARES",
    )
    subparser_edit_all_users.add_argument(
        "--max-running-jobs",
        help="max number of jobs that can be running at the same time",
        default=None,
        metavar="MAX_RUNNING_JOBS",
    )
    subparser_edit_all_users.add_argument(
        "--max-active-jobs",
        help="max number of both pending and running jobs",
        default=None,
        metavar="MAX_ACTIVE_JOBS",
    )
    subparser_edit_all_users.add_argument(
        "--max-nodes",
        help="max number of nodes all users can have across all of their running jobs",
        default=None,
        metavar="MAX_NODES",
    )
    subparser_edit_all_users.add_argument(
        "--max-cores",
        help="max number of cores all users can have across all of their running jobs",
        default=None,
        metavar="MAX_CORES",
    )
    subparser_edit_all_users.add_argument(
        "--queues",
        help="queues the users are allowed to run jobs in",
        default=None,
        metavar="QUEUE,...",
    )
    subparser_edit_all_users.add_argument(
        "--add-queue",
        help="add a queue to every user's existing queues",
        default=None,
        metavar="QUEUE",
    )
    subparser_edit_all_users.add_argument(
        "--delete-queue",
        help="remove a queue from every user's existing queues",
        default=None,
        metavar="QUEUE",
    )
    subparser_edit_all_users.add_argument(
        "--projects",
        help="projects the users are allowed to submit jobs under",
        default=None,
        metavar="PROJECT,...",
    )
    subparser_edit_all_users.add_argument(
        "--default-project",
        help=(
            "the default project the users submit jobs under when no project is "
            "specified"
        ),
        default=None,
        metavar="PROJECT",
    )
    subparser_edit_all_users.add_argument(
        "--max-sched-jobs",
        help="max number of jobs in SCHED state the user can have at any given time",
        default=None,
        metavar="NJOBS",
    )


def add_view_job_records_arg(subparsers):
    subparser_view_job_records = subparsers.add_parser(
        "view-job-records",
        help="view job records",
        formatter_class=flux.util.help_formatter(),
    )
    subparser_view_job_records.set_defaults(func="view_job_records")
    subparser_view_job_records.add_argument(
        "-u",
        "--user",
        help="username",
        metavar="USERNAME",
    )
    subparser_view_job_records.add_argument(
        "-j", "--jobid", help="jobid", metavar="JOBID"
    )
    subparser_view_job_records.add_argument(
        "-a",
        "--after-start-time",
        help=(
            "start time; accepts multiple formats: "
            "seconds since epoch timestamp or human readable timestamp "
            "(e.g. '01/01/2025', '2025-01-01 08:00:00', 'Jan 1, 2025 8am')"
        ),
        metavar="START TIME",
    )
    subparser_view_job_records.add_argument(
        "-b",
        "--before-end-time",
        help=(
            "end time; accepts multiple formats: "
            "seconds since epoch timestamp or human readable timestamp "
            "(e.g. '01/01/2025', '2025-01-01 08:00:00', 'Jan 1, 2025 8am')"
        ),
        metavar="END TIME",
    )
    subparser_view_job_records.add_argument(
        "--project",
        help="project",
        metavar="PROJECT",
    )
    subparser_view_job_records.add_argument(
        "-B",
        "--bank",
        help="bank",
        metavar="BANK",
    )
    subparser_view_job_records.add_argument(
        "-d",
        "--requested-duration",
        nargs="+",
        help=(
            "the requested duration for a job; multiple expressions can be passed as "
            "filters, e.g. -d '< 60' '> 120'"
        ),
        metavar="[EXPRESSIONS]",
    )
    subparser_view_job_records.add_argument(
        "-e",
        "--actual-duration",
        nargs="+",
        help=(
            "the actual duration for a job; multiple expressions can be passed as "
            "filters, e.g. -e '< 60' '> 120'"
        ),
        metavar="[EXPRESSIONS]",
    )
    subparser_view_job_records.add_argument(
        "-D",
        "--duration-delta",
        nargs="+",
        help=(
            "the difference between the requested duration of a job and its actual "
            "duration; multiple expressions can be passed as filters, e.g. -D '< 60' "
            "'> 120'"
        ),
        metavar="[EXPRESSIONS]",
    )
    subparser_view_job_records.add_argument(
        "-o",
        "--format",
        type=str,
        help=(
            "Specify output format using Python's string format syntax. "
            "Available fields: jobid,username,userid,t_submit,t_run,t_inactive,nnodes,"
            "project,bank"
        ),
        metavar="FORMAT",
    )


def add_create_db_arg(subparsers):
    subparser_create_db = subparsers.add_parser(
        "create-db",
        help="create the flux-accounting database",
        formatter_class=flux.util.help_formatter(),
    )
    subparser_create_db.set_defaults(func="create_db")
    subparser_create_db.add_argument(
        "--priority-usage-reset-period",
        help=(
            "the amount of time (in Flux Standard Duration or in seconds) in which job "
            " usage gets reset to 0"
        ),
        metavar=("DURATION"),
    )
    subparser_create_db.add_argument(
        "--priority-decay-half-life",
        help=(
            "contribution of historical usage in the amount of time (in Flux Standard"
            " Duration or in seconds) on the composite usage value"
        ),
        metavar=("DURATION"),
    )
    subparser_create_db.add_argument(
        "--decay-factor",
        help="the amount of decay to apply to historical usage",
        type=float,
        default=None,
        metavar="DECAY_FACTOR",
    )
    subparser_create_db.add_argument(
        "--decay-method",
        type=str.lower,
        choices=["periodic", "continuous"],
        default=None,
        help="the method to use when decaying historical usage",
    )
    subparser_create_db.add_argument(
        "--config-path",
        help=(
            "path to a TOML file with an [accounting] section used to customize "
            "the default values seeded into the database"
        ),
        metavar="PATH",
    )


def add_add_bank_arg(subparsers):
    subparser_add_bank = subparsers.add_parser(
        "add-bank", help="add a new bank", formatter_class=flux.util.help_formatter()
    )
    subparser_add_bank.set_defaults(func="add_bank")
    subparser_add_bank.add_argument(
        "bank",
        help="bank name",
        metavar="BANK",
    )
    subparser_add_bank.add_argument(
        "--parent-bank", help="parent bank name", default="", metavar="BANK"
    )
    subparser_add_bank.add_argument(
        "shares", help="number of shares to allocate to bank", metavar="SHARES"
    )
    subparser_add_bank.add_argument(
        "--priority",
        type=float,
        default=0.0,
        help="an associated priority for jobs submitted under this bank",
        metavar="PRIORITY",
    )
    subparser_add_bank.add_argument(
        "--ignore-older-than",
        help=(
            "a timestamp to which older jobs will be ignored when calculating job "
            "usage; accepts multiple formats: "
            "seconds since epoch timestamp or human readable timestamp "
            "(e.g. '01/01/2025', '2025-01-01 08:00:00', 'Jan 1, 2025 8am')"
        ),
        default=0,
        metavar="TIMESTAMP",
    )


def add_view_bank_arg(subparsers):
    subparser_view_bank = subparsers.add_parser(
        "view-bank",
        help="view bank information",
        formatter_class=flux.util.help_formatter(),
    )
    subparser_view_bank.set_defaults(func="view_bank")
    subparser_view_bank.add_argument(
        "bank",
        help="bank name",
        metavar="BANK",
    )
    subparser_view_bank.add_argument(
        "-t",
        "--tree",
        action="store_const",
        const=True,
        help="list all sub banks in a tree format with specified bank as root of tree",
        metavar="TREE",
    )
    subparser_view_bank.add_argument(
        "-u",
        "--users",
        action="store_const",
        const=True,
        help="list all potential users under bank",
        metavar="USERS",
    )
    subparser_view_bank.add_argument(
        "-P",
        "--parsable",
        action="store_const",
        const=True,
        help="list all sub banks in a parsable format with specified bank as root of tree",
        metavar="PARSABLE",
    )
    subparser_view_bank.add_argument(
        "--fields",
        type=str,
        help="list of fields to include in JSON output",
        default=None,
        metavar="BANK_ID,BANK,ACTIVE,PARENT_BANK,SHARES,JOB_USAGE",
    )
    subparser_view_bank.add_argument(
        "-o",
        "--format",
        type=str,
        default="",
        help="Specify output format using Python's string format syntax.",
        metavar="FORMAT",
    )
    subparser_view_bank.add_argument(
        "-c",
        "--concise",
        action="store_const",
        const=True,
        help="only list associations that have a job usage value > 0",
    )
    subparser_view_bank.add_argument(
        "-A",
        "--active",
        action="store_true",
        help="only list active associations under this bank",
    )


def add_delete_bank_arg(subparsers):
    subparser_delete_bank = subparsers.add_parser(
        "delete-bank", help="remove a bank", formatter_class=flux.util.help_formatter()
    )
    subparser_delete_bank.set_defaults(func="delete_bank")
    subparser_delete_bank.add_argument(
        "bank",
        help="bank name",
        metavar="BANK",
    )
    subparser_delete_bank.add_argument(
        "--force",
        action="store_const",
        const=True,
        default=False,
        help=(
            "actually remove bank from bank_table (WARNING: removing a row from "
            "the bank_table can affect a bank and its users' fair-share value; "
            "proceed with caution)"
        ),
    )


def add_edit_bank_arg(subparsers):
    subparser_edit_bank = subparsers.add_parser(
        "edit-bank",
        help="edit a bank's allocation",
        formatter_class=flux.util.help_formatter(),
    )
    subparser_edit_bank.set_defaults(func="edit_bank")
    subparser_edit_bank.add_argument(
        "bank",
        help="bank",
        metavar="BANK",
    )
    subparser_edit_bank.add_argument(
        "--shares",
        help="new shares value",
        metavar="SHARES",
    )
    subparser_edit_bank.add_argument(
        "--parent-bank",
        help="parent bank",
        metavar="BANK",
    )
    subparser_edit_bank.add_argument(
        "--priority",
        help="an associated priority for jobs submitted under this bank",
        metavar="PRIORITY",
    )
    subparser_edit_bank.add_argument(
        "--ignore-older-than",
        help=(
            "a timestamp to which older jobs will be ignored when calculating job "
            "usage; accepts multiple formats: "
            "seconds since epoch timestamp or human readable timestamp "
            "(e.g. '01/01/2025', '2025-01-01 08:00:00', 'Jan 1, 2025 8am')"
        ),
        default=None,
        metavar="TIMESTAMP",
    )


def add_list_banks_arg(subparsers):
    subparser_list_banks = subparsers.add_parser(
        "list-banks",
        help="list all banks in the flux-accounting DB",
        formatter_class=flux.util.help_formatter(),
    )
    subparser_list_banks.set_defaults(func="list_banks")
    subparser_list_banks.add_argument(
        "--inactive",
        action="store_const",
        const=True,
        help="include inactive banks in output",
    )
    subparser_list_banks.add_argument(
        "--fields",
        type=str,
        help="list of fields to include in JSON output",
        default=None,
        metavar="BANK_ID,BANK,ACTIVE,PARENT_BANK,SHARES,JOB_USAGE",
    )
    subparser_list_banks.add_argument(
        "--json",
        action="store_const",
        const=True,
        help="print output in JSON format",
    )
    subparser_list_banks.add_argument(
        "-o",
        "--format",
        type=str,
        default="",
        help="Specify output format using Python's string format syntax.",
        metavar="FORMAT",
    )


def add_bank_info_arg(subparsers):
    subparser_bank_info = subparsers.add_parser(
        "bank-info",
        help="display fairshare and priority information for banks and users",
        formatter_class=flux.util.help_formatter(),
    )
    subparser_bank_info.set_defaults(func="bank_info")
    subparser_bank_info.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="display detailed usage info",
    )
    subparser_bank_info.add_argument(
        "-P",
        "--parsable",
        action="store_true",
        help='output "|" delimited columns for easy parsing',
    )
    subparser_bank_info.add_argument(
        "-n",
        "--noheader",
        action="store_true",
        help="do not display headers",
    )
    subparser_bank_info.add_argument(
        "-x",
        "--exclude",
        metavar="BANK",
        default=None,
        help="do not display <bank> (defaults to 'expired')",
    )
    agroup = subparser_bank_info.add_mutually_exclusive_group(required=False)
    agroup.add_argument(
        "-t",
        "--tree",
        metavar="BANK",
        help="display all children of <bank>, including users",
    )
    agroup.add_argument(
        "-T",
        "--tree-no-users",
        metavar="BANK",
        help="display all children of <bank>, except users",
    )
    agroup.add_argument(
        "-r",
        "--to-root",
        metavar="BANK",
        help="display all parents for <bank>",
    )
    agroup.add_argument(
        "-u",
        "--user",
        metavar="USERNAME",
        help="display all banks for <user>",
    )


def add_update_usage_arg(subparsers):
    subparser_update_usage = subparsers.add_parser(
        "update-usage",
        help="update usage factors for associations",
        formatter_class=flux.util.help_formatter(),
    )
    subparser_update_usage.set_defaults(func="update_usage")


def add_add_queue_arg(subparsers):
    subparser_add_queue = subparsers.add_parser(
        "add-queue", help="add a new queue", formatter_class=flux.util.help_formatter()
    )

    subparser_add_queue.set_defaults(func="add_queue")
    subparser_add_queue.add_argument("queue", help="queue name", metavar="QUEUE")
    subparser_add_queue.add_argument(
        "-P",
        "--priority",
        help="associated priority for the queue",
        default=0,
        metavar="PRIORITY",
    )
    subparser_add_queue.add_argument(
        "--max-running-jobs",
        help="max number of running jobs an association can have in the queue",
        default=100,
        metavar="MAX_RUNNING_JOBS",
    )
    subparser_add_queue.add_argument(
        "--max-sched-jobs",
        type=int,
        help=(
            "max number of jobs in SCHED state an association can have in this queue "
            "at any given time"
        ),
        default=INTEGER_MAX,
        metavar="NJOBS",
    )
    subparser_add_queue.add_argument(
        "-msn",
        "--max-sched-nodes-per-assoc",
        type=int,
        help=(
            "max number of nodes an association can have across all of their jobs "
            "in SCHED state or RUN state in this queue at any given time"
        ),
        default=INTEGER_MAX,
        metavar="NNODES",
    )
    subparser_add_queue.add_argument(
        "-msc",
        "--max-sched-cores-per-assoc",
        type=int,
        help=(
            "max number of cores an association can have across all of their jobs "
            "in SCHED state or RUN state in this queue at any given time"
        ),
        default=INTEGER_MAX,
        metavar="NCORES",
    )
    subparser_add_queue.add_argument(
        "--max-nodes",
        type=int,
        help=(
            "max number of nodes in SCHED/RUN state across all associations' jobs in "
            "this queue at any given time"
        ),
        default=INTEGER_MAX,
        metavar="NNODES",
    )
    subparser_add_queue.add_argument(
        "--max-cores",
        type=int,
        help=(
            "max number of cores in SCHED/RUN state across all associations' jobs in "
            "this queue at any given time"
        ),
        default=INTEGER_MAX,
        metavar="NCORES",
    )


def add_view_queue_arg(subparsers):
    subparser_view_queue = subparsers.add_parser(
        "view-queue",
        help="view queue information",
        formatter_class=flux.util.help_formatter(),
    )

    subparser_view_queue.set_defaults(func="view_queue")
    subparser_view_queue.add_argument("queue", help="queue name", metavar="QUEUE")
    subparser_view_queue.add_argument(
        "--parsable",
        action="store_const",
        const=True,
        help="print all information about a queue on one line",
        metavar="PARSABLE",
    )
    subparser_view_queue.add_argument(
        "-o",
        "--format",
        type=str,
        default="",
        help="Specify output format using Python's string format syntax.",
        metavar="FORMAT",
    )


def add_edit_queue_arg(subparsers):
    subparser_edit_queue = subparsers.add_parser(
        "edit-queue",
        help="edit a queue's priority",
        formatter_class=flux.util.help_formatter(),
    )

    subparser_edit_queue.set_defaults(func="edit_queue")
    subparser_edit_queue.add_argument("queue", help="queue name", metavar="QUEUE")
    subparser_edit_queue.add_argument(
        "-P",
        "--priority",
        type=int,
        help="associated priority for the queue",
        default=None,
        metavar="PRIORITY",
    )
    subparser_edit_queue.add_argument(
        "--max-running-jobs",
        type=int,
        help="max number of running jobs an association can have in the queue",
        default=None,
        metavar="MAX_RUNNING_JOBS",
    )
    subparser_edit_queue.add_argument(
        "--max-sched-jobs",
        type=int,
        help=(
            "max number of jobs in SCHED state an association can have in this queue "
            "at any given time"
        ),
        default=None,
        metavar="NJOBS",
    )
    subparser_edit_queue.add_argument(
        "-msn",
        "--max-sched-nodes-per-assoc",
        type=int,
        help=(
            "max number of nodes an association can have across all of their jobs "
            "in SCHED state or RUN state in this queue at any given time"
        ),
        default=None,
        metavar="NNODES",
    )
    subparser_edit_queue.add_argument(
        "-msc",
        "--max-sched-cores-per-assoc",
        type=int,
        help=(
            "max number of cores an association can have across all of their jobs "
            "in SCHED state or RUN state in this queue at any given time"
        ),
        default=None,
        metavar="NCORES",
    )
    subparser_edit_queue.add_argument(
        "--max-nodes",
        type=int,
        help=(
            "max number of nodes in SCHED/RUN state across all associations' jobs in "
            "this queue at any given time"
        ),
        default=None,
        metavar="NNODES",
    )
    subparser_edit_queue.add_argument(
        "--max-cores",
        type=int,
        help=(
            "max number of cores in SCHED/RUN state across all associations' jobs in "
            "this queue at any given time"
        ),
        default=None,
        metavar="NCORES",
    )


def add_delete_queue_arg(subparsers):
    subparser_delete_queue = subparsers.add_parser(
        "delete-queue",
        help="remove a queue",
        formatter_class=flux.util.help_formatter(),
    )

    subparser_delete_queue.set_defaults(func="delete_queue")
    subparser_delete_queue.add_argument("queue", help="queue name", metavar="QUEUE")


def add_add_project_arg(subparsers):
    subparser_add_project = subparsers.add_parser(
        "add-project",
        help="add a new project",
        formatter_class=flux.util.help_formatter(),
    )

    subparser_add_project.set_defaults(func="add_project")
    subparser_add_project.add_argument(
        "project", help="project name", metavar="PROJECT"
    )


def add_view_project_arg(subparsers):
    subparser_view_project = subparsers.add_parser(
        "view-project",
        help="view project information",
        formatter_class=flux.util.help_formatter(),
    )

    subparser_view_project.set_defaults(func="view_project")
    subparser_view_project.add_argument(
        "project", help="project name", metavar="PROJECT"
    )
    subparser_view_project.add_argument(
        "--parsable",
        action="store_const",
        const=True,
        help="print all information about a project on one line",
        metavar="PARSABLE",
    )
    subparser_view_project.add_argument(
        "-o",
        "--format",
        help="Specify output format using Python's string format syntax.",
        metavar="FORMAT",
    )


def add_delete_project_arg(subparsers):
    subparser_delete_project = subparsers.add_parser(
        "delete-project",
        help="remove a project",
        formatter_class=flux.util.help_formatter(),
    )

    subparser_delete_project.set_defaults(func="delete_project")
    subparser_delete_project.add_argument(
        "project", help="project name", metavar="PROJECT"
    )


def add_list_projects_arg(subparsers):
    subparser_list_projects = subparsers.add_parser(
        "list-projects",
        help="list all registered projects",
        formatter_class=flux.util.help_formatter(),
    )

    subparser_list_projects.set_defaults(func="list_projects")
    subparser_list_projects.add_argument(
        "--fields",
        help="list of fields to include in output",
        default=None,
        metavar="PROJECT_ID,PROJECT,USAGE",
    )
    subparser_list_projects.add_argument(
        "--json",
        action="store_const",
        const=True,
        help="list all projects in json format",
    )
    subparser_list_projects.add_argument(
        "-o",
        "--format",
        help="Specify output format using Python's string format syntax.",
        metavar="FORMAT",
    )


def add_scrub_job_records_arg(subparsers):
    subparser = subparsers.add_parser(
        "scrub-old-jobs",
        help="clean job-archive of old job records",
        formatter_class=flux.util.help_formatter(),
    )

    subparser.set_defaults(func="scrub_old_jobs")
    subparser.add_argument(
        "num_weeks",
        help="delete jobs that have finished more than NUM_WEEKS ago",
        type=int,
        nargs="?",
        metavar="NUM_WEEKS",
        default=26,
    )


def add_export_db_arg(subparsers):
    subparser = subparsers.add_parser(
        "export-db",
        help="extract flux-accounting DB information into separate .csv files",
        formatter_class=flux.util.help_formatter(),
    )
    subparser.set_defaults(func="export_db")
    subparser.add_argument(
        "-F",
        "--fairshare-emulate",
        action="store_true",
        help="export as JSON hierarchy for flux account fairshare-emulate",
    )


def add_pop_db_arg(subparsers):
    subparser = subparsers.add_parser(
        "pop-db",
        help="populate a table in the flux-accounting DB with a .csv file",
        formatter_class=flux.util.help_formatter(),
    )
    subparser.set_defaults(func="pop_db")
    subparser.add_argument(
        "-c",
        "--csv-file",
        help="path to a .csv file containing table information",
        metavar="FILE",
    )
    subparser.add_argument(
        "-f", "--fields", help="which fields to insert into the table"
    )


def add_list_queues_arg(subparsers):
    subparser_list_queues = subparsers.add_parser(
        "list-queues",
        help="list all queues in the flux-accounting DB",
        formatter_class=flux.util.help_formatter(),
    )
    subparser_list_queues.set_defaults(func="list_queues")
    subparser_list_queues.add_argument(
        "--fields",
        type=str,
        help="list of fields to include in JSON output",
        default=None,
        metavar=(
            "QUEUE,PRIORITY,MAX_RUNNING_JOBS,MAX_SCHED_JOBS,"
            "MAX_SCHED_NODES_PER_ASSOC,MAX_SCHED_CORES_PER_ASSOC,MAX_NODES,MAX_CORES"
        ),
    )
    subparser_list_queues.add_argument(
        "--json",
        action="store_const",
        const=True,
        help="print output in JSON format",
    )
    subparser_list_queues.add_argument(
        "-o",
        "--format",
        type=str,
        default="",
        help="Specify output format using Python's string format syntax.",
        metavar="FORMAT",
    )


def add_view_priority_factor_arg(subparsers):
    subparser_view_priority_factor = subparsers.add_parser(
        "view-factor",
        help="view the configuration about a particular priority factor",
        formatter_class=flux.util.help_formatter(),
    )
    subparser_view_priority_factor.set_defaults(func="view_factor")
    subparser_view_priority_factor.add_argument(
        "factor",
        type=str,
        help="the name of the factor",
        metavar="FACTOR",
    )
    subparser_view_priority_factor.add_argument(
        "--json",
        action="store_const",
        const=True,
        help="print output in JSON format",
    )
    subparser_view_priority_factor.add_argument(
        "-o",
        "--format",
        type=str,
        default="",
        help="specify output format using Python's string format syntax",
        metavar="FORMAT",
    )


def add_edit_priority_factor_arg(subparsers):
    subparser_edit_priority_factor = subparsers.add_parser(
        "edit-factor",
        help="edit the integer weight for a particular priority factor",
        formatter_class=flux.util.help_formatter(),
    )
    subparser_edit_priority_factor.set_defaults(func="edit_factor")
    subparser_edit_priority_factor.add_argument(
        "--factor",
        type=str,
        required=True,
        help="the name of the factor",
        metavar="FACTOR",
    )
    subparser_edit_priority_factor.add_argument(
        "--weight",
        type=int,
        required=True,
        help="the new integer weight for the priority factor",
        metavar="WEIGHT",
    )


def add_list_priority_factors(subparsers):
    subparser_list_factors = subparsers.add_parser(
        "list-factors",
        help="list all priority factors in the flux-accounting DB",
        formatter_class=flux.util.help_formatter(),
    )
    subparser_list_factors.set_defaults(func="list_factors")
    subparser_list_factors.add_argument(
        "--fields",
        type=str,
        help="list of fields to include in output",
        default=None,
        metavar="FACTOR,WEIGHT",
    )
    subparser_list_factors.add_argument(
        "--json",
        action="store_const",
        const=True,
        help="print output in JSON format",
    )
    subparser_list_factors.add_argument(
        "-o",
        "--format",
        type=str,
        default="",
        help="specify output format using Python's string format syntax",
        metavar="FORMAT",
    )


def add_reset_priority_factors_arg(subparsers):
    subparser_reset_factors = subparsers.add_parser(
        "reset-factors",
        help="reset the priority factors and their weights to default values",
        formatter_class=flux.util.help_formatter(),
    )
    subparser_reset_factors.set_defaults(func="reset_factors")


def add_jobs_arg(subparsers):
    subparser_jobs = subparsers.add_parser(
        "jobs",
        help="see a compact breakdown of active job's and how their priorities were calculated",
        formatter_class=flux.util.help_formatter(),
    )
    subparser_jobs.set_defaults(func="jobs")
    subparser_jobs.add_argument(
        "username",
        help="username to look up jobs for",
        type=str,
        metavar="USERNAME",
    )
    subparser_jobs.add_argument(
        "--bank",
        help="list all jobs under a certain bank",
        type=str,
        metavar="BANK",
    )
    subparser_jobs.add_argument(
        "--queue",
        help="list all jobs under a certain queue",
        type=str,
        metavar="QUEUE",
    )
    subparser_jobs.add_argument(
        "-o",
        "--format",
        type=str,
        default="",
        help="specify output format using Python's string format syntax",
        metavar="FORMAT",
    )
    subparser_jobs.add_argument(
        "-f",
        "--filter",
        help="list jobs with specific job state or result",
        metavar="STATES|RESULTS",
    )
    subparser_jobs.add_argument(
        "-c",
        "--count",
        default=0,
        help="limit output to N jobs (default shows all jobs for association)",
        metavar="N",
    )
    subparser_jobs.add_argument(
        "--since",
        type=str,
        default="0.0",
        help="include jobs that have become inactive since WHEN",
        metavar="WHEN",
    )
    subparser_jobs.add_argument(
        "-j",
        "--jobids",
        nargs="+",
        default=None,
        help="see priority for a specific job or set of jobs",
        metavar="JOBID",
    )
    subparser_jobs.add_argument(
        "-v",
        "--verbose",
        action="store_const",
        const=True,
        help="see detailed priority calculation for a specific job or set of jobs",
    )


def add_estimate_priority_arg(subparsers):
    subparser_estimate_priority = subparsers.add_parser(
        "estimate-priority",
        help="estimate job priority",
        formatter_class=flux.util.help_formatter(),
    )
    subparser_estimate_priority.set_defaults(func="estimate_priority")
    group = subparser_estimate_priority.add_mutually_exclusive_group()
    group.add_argument(
        "--bank",
        help="bank to estimate priority under",
        type=str,
        metavar="BANK",
    )
    group.add_argument(
        "--all-banks",
        action="store_const",
        const=True,
        help="estimate priority under every bank",
    )
    subparser_estimate_priority.add_argument(
        "--queue",
        help="queue to estimate priority under",
        type=str,
        metavar="QUEUE",
    )
    subparser_estimate_priority.add_argument(
        "--urgency",
        help="job urgency to use in the estimate",
        type=int,
        default=16,
        metavar="N",
    )
    subparser_estimate_priority.add_argument(
        "--json",
        action="store_const",
        const=True,
        help="print output in JSON format",
    )


def add_show_usage_arg(subparsers):
    subparsers_visuals = subparsers.add_parser(
        "show-usage",
        help="graph job usage values from the flux-accounting database",
        formatter_class=flux.util.help_formatter(),
    )
    subparsers_visuals.set_defaults(func="show_usage")
    subparsers_visuals.add_argument(
        "table",
        help="the type of job usage data to visualize ",
        type=str,
        choices=["associations", "banks"],
    )
    subparsers_visuals.add_argument(
        "-n",
        "--limit",
        help="the number of rows to display on the bar chart",
        type=int,
        default=10,
        metavar="LIMIT",
    )


def add_synchronize_userids_arg(subparsers):
    subparsers_sync_userids = subparsers.add_parser(
        "sync-userids",
        help="synchronize userids for associations across tables",
        formatter_class=flux.util.help_formatter(),
    )
    subparsers_sync_userids.set_defaults(func="sync_userids")


def add_export_json_arg(subparsers):
    subparsers_init_plugin = subparsers.add_parser(
        "export-json",
        help=(
            "export flux-accounting database information as a JSON object (to be used "
            "to initialize the multi-factor priority plugin)"
        ),
        formatter_class=flux.util.help_formatter(),
    )
    subparsers_init_plugin.set_defaults(func="export_json")


def view_usage_report(subparsers):
    subparsers_view_usage_report = subparsers.add_parser(
        "view-usage-report",
        help="calculate usage for a user, bank, or association",
        formatter_class=flux.util.help_formatter(),
    )
    subparsers_view_usage_report.set_defaults(func="view_usage_report")
    subparsers_view_usage_report.add_argument(
        "-s",
        "--start",
        help=(
            "start time; accepts multiple formats: "
            "seconds since epoch timestamp or human readable timestamp "
            "(e.g. '01/01/2025', '2025-01-01 08:00:00', 'Jan 1, 2025 8am')"
        ),
        metavar="DATE",
    )
    subparsers_view_usage_report.add_argument(
        "-e",
        "--end",
        help=(
            "end time; accepts multiple formats: "
            "seconds since epoch timestamp or human readable timestamp "
            "(e.g. '01/01/2025', '2025-01-01 08:00:00', 'Jan 1, 2025 8am')"
        ),
        metavar="DATE",
    )
    subparsers_view_usage_report.add_argument(
        "-u",
        "--username",
        help="only calculate usage for USERNAME",
        metavar="USERNAME",
    )
    subparsers_view_usage_report.add_argument(
        "-b",
        "--bank",
        help="only calculate usage for BANK",
        metavar="BANK",
    )
    subparsers_view_usage_report.add_argument(
        "-r",
        "--report-type",
        help="specify how data should be binned",
        metavar="bybank|byuser|byassociation|byjobname",
        type=str,
        choices=["bybank", "byuser", "byassociation", "byjobname"],
    )
    subparsers_view_usage_report.add_argument(
        "-t",
        "--time-unit",
        help="specify time unit for data",
        metavar="hour|min|sec",
        choices=["hour", "min", "sec"],
    )
    subparsers_view_usage_report.add_argument(
        "-S",
        "--job-size-bins",
        help="bin by job sizes",
        metavar="NNODES,NNODES,...",
    )


def add_clear_usage_arg(subparsers):
    subparsers_clear_usage = subparsers.add_parser(
        "clear-usage",
        help="clear the usage for one or more banks",
        formatter_class=flux.util.help_formatter(),
    )
    subparsers_clear_usage.set_defaults(func="clear_usage")
    subparsers_clear_usage.add_argument(
        "banks",
        help="the banks for which their usage will be cleared",
        nargs="+",
        metavar="BANK",
    )
    subparsers_clear_usage.add_argument(
        "--ignore-older-than",
        help=(
            "a timestamp to which older jobs will be ignored when calculating job "
            "usage; accepts multiple formats: "
            "seconds since epoch timestamp or human readable timestamp "
            "(e.g. '01/01/2025', '2025-01-01 08:00:00', 'Jan 1, 2025 8am')"
        ),
        default=None,
        metavar="TIMESTAMP",
    )


def add_add_config_arg(subparsers):
    subparsers_add_config = subparsers.add_parser(
        "add-config",
        help="add a key-value pair to config_table",
        formatter_class=flux.util.help_formatter(),
    )
    subparsers_add_config.set_defaults(func="add_config")
    subparsers_add_config.add_argument(
        "key_value_string",
        help="the key-value string to be added to config_table",
        metavar="KEY=VALUE",
    )


def add_view_config_arg(subparsers):
    subparsers_view_config = subparsers.add_parser(
        "view-config",
        help="view a key-value pair from config_table",
        formatter_class=flux.util.help_formatter(),
    )
    subparsers_view_config.set_defaults(func="view_config")
    subparsers_view_config.add_argument(
        "key",
        help="the key of the key-value pair in config_table",
        metavar="KEY",
    )
    subparsers_view_config.add_argument(
        "--json",
        action="store_true",
        help="print output in JSON format",
    )
    subparsers_view_config.add_argument(
        "-o",
        "--format",
        type=str,
        default="",
        help="specify output format using Python's string format syntax",
        metavar="FORMAT",
    )


def add_edit_config_arg(subparsers):
    subparsers_edit_config = subparsers.add_parser(
        "edit-config",
        help="edit one or more key-value pairs in config_table",
        formatter_class=flux.util.help_formatter(),
        description="Edit configuration values. WARNING: in periodic decay mode, "
        "changing "
        "priority_usage_reset_period, priority_decay_half_life, or decay_factor "
        "resets job usage for every association to 0.0 and re-bins all job "
        "usage bins. In continuous decay mode, only priority_decay_half_life "
        "and decay_factor trigger the reset. "
        "Changing decay_method from continuous to periodic also resets "
        "usage.",
    )
    subparsers_edit_config.set_defaults(func="edit_config")
    subparsers_edit_config.add_argument(
        "key_value_strings",
        help="the key-value strings to be edited in config_table",
        metavar="KEY=VALUE",
        nargs="+",
    )


def add_delete_config_arg(subparsers):
    subparsers_delete_config = subparsers.add_parser(
        "delete-config",
        help="delete a key-value pair from config_table",
        formatter_class=flux.util.help_formatter(),
    )
    subparsers_delete_config.set_defaults(func="delete_config")
    subparsers_delete_config.add_argument(
        "key",
        help="the key-value string to be removed from config_table",
        metavar="KEY",
    )


def add_list_configs(subparsers):
    subparser_list_configs = subparsers.add_parser(
        "list-configs",
        help="list all priority configs in the flux-accounting DB",
        formatter_class=flux.util.help_formatter(),
    )
    subparser_list_configs.set_defaults(func="list_configs")
    subparser_list_configs.add_argument(
        "--fields",
        type=str,
        help="list of fields to include in output",
        default=None,
        metavar="KEY,VALUE",
    )
    subparser_list_configs.add_argument(
        "--json",
        action="store_true",
        help="print output in JSON format",
    )
    subparser_list_configs.add_argument(
        "-o",
        "--format",
        type=str,
        default="",
        help="specify output format using Python's string format syntax",
        metavar="FORMAT",
    )


def add_arguments_to_parser(parser, subparsers):
    add_path_arg(parser)
    add_view_user_arg(subparsers)
    add_list_users_arg(subparsers)
    add_add_user_arg(subparsers)
    add_delete_user_arg(subparsers)
    add_edit_user_arg(subparsers)
    add_view_job_records_arg(subparsers)
    add_create_db_arg(subparsers)
    add_add_bank_arg(subparsers)
    add_view_bank_arg(subparsers)
    add_delete_bank_arg(subparsers)
    add_edit_bank_arg(subparsers)
    add_list_banks_arg(subparsers)
    add_bank_info_arg(subparsers)
    add_update_usage_arg(subparsers)
    add_add_queue_arg(subparsers)
    add_view_queue_arg(subparsers)
    add_edit_queue_arg(subparsers)
    add_delete_queue_arg(subparsers)
    add_add_project_arg(subparsers)
    add_view_project_arg(subparsers)
    add_delete_project_arg(subparsers)
    add_list_projects_arg(subparsers)
    add_scrub_job_records_arg(subparsers)
    add_export_db_arg(subparsers)
    add_pop_db_arg(subparsers)
    add_list_queues_arg(subparsers)
    add_view_priority_factor_arg(subparsers)
    add_edit_priority_factor_arg(subparsers)
    add_list_priority_factors(subparsers)
    add_reset_priority_factors_arg(subparsers)
    add_jobs_arg(subparsers)
    add_estimate_priority_arg(subparsers)
    add_show_usage_arg(subparsers)
    add_edit_all_users_arg(subparsers)
    add_synchronize_userids_arg(subparsers)
    add_export_json_arg(subparsers)
    view_usage_report(subparsers)
    add_clear_usage_arg(subparsers)
    add_add_config_arg(subparsers)
    add_view_config_arg(subparsers)
    add_edit_config_arg(subparsers)
    add_delete_config_arg(subparsers)
    add_list_configs(subparsers)


def set_db_location(args):
    path = args.path if args.path else paths.DB_PATH

    return path


def select_accounting_function(args, parser):
    data = vars(args)

    if args.func == "estimate_priority":
        rows = prio.estimate_priority_rows(
            bank=args.bank,
            all_banks=args.all_banks or False,
            queue=args.queue,
            urgency=args.urgency,
        )
        print(prio.format_priority_estimates(rows, json_fmt=args.json))
        if not prio.estimate_priority_succeeded(rows):
            sys.exit(1)
        return

    if args.func == "jobs":
        print(
            prio.client_job_priorities(
                flux.Flux(),
                username=args.username,
                bank=args.bank,
                queue=args.queue,
                format_string=args.format,
                filters=args.filter,
                max_entries=args.count,
                since=args.since,
                jobids=args.jobids,
                verbose=args.verbose,
            )
        )
        return

    # map each command to the corresponding accounting RPC call
    func_map = {
        "view_user": "accounting.view_user",
        "list_users": "accounting.list_users",
        "add_user": "accounting.add_user",
        "delete_user": "accounting.delete_user",
        "edit_user": "accounting.edit_user",
        "view_job_records": "accounting.view_job_records",
        "add_bank": "accounting.add_bank",
        "view_bank": "accounting.view_bank",
        "delete_bank": "accounting.delete_bank",
        "edit_bank": "accounting.edit_bank",
        "list_banks": "accounting.list_banks",
        "bank_info": "accounting.bank_info",
        "add_queue": "accounting.add_queue",
        "view_queue": "accounting.view_queue",
        "delete_queue": "accounting.delete_queue",
        "edit_queue": "accounting.edit_queue",
        "add_project": "accounting.add_project",
        "view_project": "accounting.view_project",
        "delete_project": "accounting.delete_project",
        "list_projects": "accounting.list_projects",
        "scrub_old_jobs": "accounting.scrub_old_jobs",
        "export_db": "accounting.export_db",
        "pop_db": "accounting.pop_db",
        "list_queues": "accounting.list_queues",
        "view_factor": "accounting.view_factor",
        "edit_factor": "accounting.edit_factor",
        "list_factors": "accounting.list_factors",
        "reset_factors": "accounting.reset_factors",
        "show_usage": "accounting.show_usage",
        "edit_all_users": "accounting.edit_all_users",
        "sync_userids": "accounting.sync_userids",
        "export_json": "accounting.export_json",
        "view_usage_report": "accounting.view_usage_report",
        "clear_usage": "accounting.clear_usage",
        "add_config": "accounting.add_config",
        "view_config": "accounting.view_config",
        "edit_config": "accounting.edit_config",
        "delete_config": "accounting.delete_config",
        "list_configs": "accounting.list_configs",
    }

    # map each read command to the function that formats the data the service
    # returns for it
    render_map = {
        "view_user": lambda result, args: fmt.render_view_user(
            result, args.parsable, args.list_banks, args.format
        ),
        "view_job_records": lambda result, args: fmt.render_job_records(
            result, args.format
        ),
        "list_users": lambda result, args: fmt.render_rows(
            result, args.json, args.format
        ),
        "view_bank": lambda result, args: fmt.render_view_bank(
            result, args.bank, args.tree, args.users, args.parsable, args.format
        ),
        "list_banks": lambda result, args: fmt.render_rows(
            result, args.json, args.format
        ),
        "bank_info": lambda result, args: fmt.render_bank_info(
            result, args.verbose, args.parsable, args.noheader
        ),
        "view_queue": lambda result, args: fmt.render_view_rows(
            result, args.parsable, args.format
        ),
        "list_queues": lambda result, args: fmt.render_rows(
            result, args.json, args.format
        ),
        "view_project": lambda result, args: fmt.render_view_rows(
            result, args.parsable, args.format
        ),
        "list_projects": lambda result, args: fmt.render_rows(
            result, args.json, args.format
        ),
        "view_factor": lambda result, args: fmt.render_rows(
            result, args.json, args.format
        ),
        "list_factors": lambda result, args: fmt.render_rows(
            result, args.json, args.format
        ),
        "show_usage": lambda result, args: vis.render_show_usage(result, args.table),
        "view_usage_report": lambda result, args: fmt.render_usage_report(result),
        "view_config": lambda result, args: fmt.render_rows(
            result, args.json, args.format
        ),
        "list_configs": lambda result, args: fmt.render_rows(
            result, args.json, args.format
        ),
    }

    if args.func == "view_bank" and args.parsable and not args.tree:
        # checked here since the service does not see --parsable
        raise ValueError(
            "view-bank: ValueError: -P/--parsable can only be passed with -t/--tree"
        )

    if args.func in render_map:
        # the output options are only used by the client
        data = {
            key: val
            for key, val in data.items()
            if key not in ("format", "json", "parsable")
        }
        if "fields" in data:
            data["fields"] = args.fields.split(",") if args.fields else None
        if args.func == "view_job_records":
            # only fetch the raw R of each job if the format string can use it
            data["include_resources"] = "resources" in (args.format or "")
        if args.func == "bank_info":
            # the service cannot tell who is running the command
            data["user"] = default_bank_info_target(
                args.user, args.tree, args.tree_no_users, args.to_root
            )

    if args.func in func_map:
        return_val = flux.Flux().rpc(func_map[args.func], data).get()
    else:
        parser.print_usage()
        return

    if args.func in render_map:
        try:
            output = render_map[args.func](return_val[args.func], args)
        except Exception as exc:  # pylint: disable=broad-except
            # keep the error shape of the service: "<topic>: <type>: <message>"
            topic = args.func.replace("_", "-")
            raise ValueError(f"{topic}: {type(exc).__name__}: {exc}") from exc
        print(output)
        return

    if list(return_val.values())[0] != 0:
        print(list(return_val.values())[0])


LOGGER = logging.getLogger("flux-account")


@flux.util.CLIMain(LOGGER)
def main():

    parser = ArgumentParser(
        allow_abbrev=True,
        description="""
        Description: Translate command line arguments into
        SQLite instructions for the Flux Accounting Database.
        """,
    )
    subparsers = parser.add_subparsers(help="sub-command help", dest="subcommand")
    subparsers.required = True

    add_arguments_to_parser(parser, subparsers)
    args = parser.parse_args()

    path = set_db_location(args)

    # if we are creating the DB for the first time, we need
    # to ONLY create the DB and then exit out successfully
    if args.func == "create_db":
        c.create_db(
            path,
            args.priority_usage_reset_period,
            args.priority_decay_half_life,
            args.decay_factor,
            args.config_path,
            args.decay_method,
        )
        sys.exit(0)

    if args.func == "update_usage":
        # temporary workaround while admins adjust cron scripts to accurately
        # reflect the new "flux account-update-usage" syntax
        LOGGER.warning(
            "update-usage is deprecated. Use 'flux account-update-usage instead."
        )
        LOGGER.info("running 'flux account-update-usage locally")
        try:
            handle = flux.Flux()
            if handle.get_rank() != 0:
                raise Exception(
                    f"flux account-update-usage can only run on rank 0. "
                    f"Current rank={handle.get_rank()}"
                )
            subprocess.run(
                [
                    "flux",
                    "account-update-usage",
                    "-p",
                    path,
                ],
                check=True,
            )
        except SystemExit as exc:
            LOGGER.error("update-usage: %s", (exc))
            sys.exit(1)
        sys.exit(0)

    select_accounting_function(args, parser)


if __name__ == "__main__":
    main()
