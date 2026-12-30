/************************************************************\
 * Copyright 2026 Lawrence Livermore National Security, LLC
 * (c.f. AUTHORS, NOTICE.LLNS, COPYING)
 *
 * This file is part of the Flux resource manager framework.
 * For details, see https://github.com/flux-framework.
 *
 * SPDX-License-Identifier: LGPL-3.0
\************************************************************/

extern "C" {
#if HAVE_CONFIG_H
#include "config.h"
#endif
}

#include <cerrno>

#include "src/plugins/accounting.hpp"
#include "alloc_fail.hpp"
#include "src/common/libtap/tap.h"

static void init_job (Job &job)
{
    job.resources["node"] = 2;
    job.resources["core"] = 8;
}


static bool empty_usage (const Association &assoc)
{
    if (assoc.cur_active_jobs || assoc.cur_run_jobs || assoc.cur_sched_jobs
        || assoc.cur_nodes || assoc.cur_cores)
        return false;
    for (const auto &entry : assoc.queue_usage) {
        const QueueUsage &queue = entry.second;

        if (queue.cur_run_jobs || queue.cur_nodes || queue.cur_sched_jobs
            || queue.cur_sched_nodes || queue.cur_sched_cores)
            return false;
    }
    return true;
}


static void test_active_charge_lifecycle ()
{
    Association first = {};
    Association second = {};
    Job job;

    init_job (job);
    ok (!job.active_charged (), "new job has no active charge");
    ok (job.active_assoc () == nullptr, "new job has no active owner");
    ok (job.charge_active (&first), "first active charge succeeds");
    ok (job.active_charged (), "job records its active charge");
    ok (job.active_assoc () == &first, "job records its active owner");
    ok (first.cur_active_jobs == 1, "first association owns active charge");
    ok (!job.charge_active (&first), "repeated active charge is a no-op");
    ok (!job.charge_active (&second),
        "charging another association requires a move");
    ok (first.cur_active_jobs == 1 && second.cur_active_jobs == 0,
        "failed charges do not change active counts");
    ok (job.release_active (), "active charge is released");
    ok (!job.release_active (), "repeated active release is a no-op");
    ok (!job.active_charged (), "released job has no active charge");
    ok (empty_usage (first) && empty_usage (second),
        "active lifecycle leaves associations empty");
}


static void test_active_moves ()
{
    Association first = {};
    Association second = {};
    Job one;
    Job two;

    init_job (one);
    init_job (two);
    one.charge_active (&first);
    two.charge_active (&first);
    ok (first.cur_active_jobs == 2, "multiple jobs contribute to active usage");
    Job::move_t active_move (one);
    ok (active_move.prepare (&second, "debug") == 0, "prepare active move");
    ok (!active_move.commit (),
        "moving only active usage does not report freed usage");
    ok (one.active_charged () && two.active_charged (),
        "moving one job preserves both jobs' active charges");
    ok (first.cur_active_jobs == 1 && second.cur_active_jobs == 1,
        "only the selected job moves");
    ok (one.active_assoc () == &second && two.active_assoc () == &first,
        "moved job records its new active owner");
    Job::move_t queue_move (one);
    ok (queue_move.prepare (&second, "batch") == 0, "prepare queue-only move");
    ok (!queue_move.commit (),
        "queue-only move does not move active usage");
    ok (first.cur_active_jobs == 1 && second.cur_active_jobs == 1,
        "queue-only move preserves active counts");
    Job::move_t repeated_move (one);
    ok (repeated_move.prepare (&second, "batch") == 0,
        "prepare repeated move");
    ok (!repeated_move.commit (), "repeated move is a no-op");
    one.release_active ();
    two.release_active ();
    ok (empty_usage (first) && empty_usage (second),
        "moved jobs release their recorded owners");
}


static void test_bank_move ()
{
    Association first = {};
    Association second = {};
    Job job;

    init_job (job);
    first.bank_name = "A";
    second.bank_name = "B";
    job.charge_active (&first);
    job.charge_sched (&first, "batch");

    Job::move_t move (job);
    ok (move.prepare (&second, "batch") == 0, "prepare bank move");
    ok (move.commit (),
        "usage moves between banks without a queue change");
    ok (empty_usage (first), "bank move releases usage from bank A");
    ok (second.cur_active_jobs == 1 && second.cur_sched_jobs == 1,
        "bank B receives active and SCHED job usage");
    ok (second.queue_usage["batch"].cur_sched_nodes == 2
        && second.queue_usage["batch"].cur_sched_cores == 8,
        "bank B receives SCHED resources in the existing queue");

    job.release_active ();
    job.release_sched_jobs ();
    job.release_sched_resources ();
    ok (empty_usage (second), "moved bank usage releases cleanly");
}


/*
 * SCHED accounting records a snapshot of the resources held when the charge
 * is created. Change the Job's current resources after charging it, then move
 * its active and SCHED usage together. The destination must receive the
 * original two-node, eight-core charge rather than the updated values, or the
 * transfer and later release would leave the association counters unbalanced.
 */
static void test_combined_usage_moves ()
{
    Association first = {};
    Association second = {};
    Job job;

    init_job (job);
    job.charge_active (&first);
    job.charge_sched (&first, "batch");
    job.resources["node"] = 20;
    job.resources["core"] = 80;
    Job::move_t combined_move (job);
    ok (combined_move.prepare (&second, "debug") == 0,
        "prepare active and SCHED usage move");
    ok (combined_move.commit (),
        "active and SCHED usage move together");
    ok (empty_usage (first), "move releases all usage from old association");
    ok (second.cur_active_jobs == 1 && second.cur_sched_jobs == 1
        && second.queue_usage["debug"].cur_sched_nodes == 2
        && second.queue_usage["debug"].cur_sched_cores == 8,
        "move preserves the charged SCHED resource snapshot");

    job.release_sched_jobs ();
    Job::move_t partial_move (job);
    ok (partial_move.prepare (&first, "batch") == 0,
        "prepare partially released SCHED usage move");
    ok (partial_move.commit (),
        "partially released SCHED usage moves with active usage");
    ok (empty_usage (second), "partial move clears previous owner and queue");
    ok (first.cur_active_jobs == 1 && first.cur_sched_jobs == 0
        && first.queue_usage["batch"].cur_sched_nodes == 2
        && first.queue_usage["batch"].cur_sched_cores == 8,
        "partial move does not recreate released SCHED job usage");
    job.release_active ();
    ok (!job.active_charged () && job.sched_resources_charged (),
        "active charge can be released while SCHED resources remain charged");
    job.release_sched_resources ();
    ok (empty_usage (first), "combined usage releases cleanly");
}


static void test_move_without_usage ()
{
    Association first = {};
    Association second = {};
    Job job;

    init_job (job);
    job.charge_active (&first);
    job.release_active ();
    Job::move_t move (job);
    ok (move.prepare (&second, "debug") == 0, "prepare uncharged job move");
    ok (!move.commit (),
        "moving an uncharged job does not invent usage");
    ok (!job.active_charged (),
        "uncharged move does not create an active charge");
    ok (job.queue == "debug", "uncharged move still updates job queue");
    ok (first.queue_usage.empty () && second.queue_usage.empty (),
        "uncharged move does not create queue-usage entries");
    ok (empty_usage (first) && empty_usage (second),
        "uncharged move leaves associations empty");
    ok (first.cur_run_jobs == 0 && second.cur_run_jobs == 0,
        "active accounting does not alter running counts");
}


static void test_discard_prepared_move ()
{
    Association first = {};
    Association second = {};
    Job job;

    init_job (job);
    job.charge_active (&first);
    job.charge_sched (&first, "batch");
    {
        Job::move_t move (job);
        ok (move.prepare (&second, "debug") == 0, "prepare a combined move");
        ok (job.queue == "batch" && first.cur_active_jobs == 1
            && first.cur_sched_jobs == 1 && empty_usage (second),
            "preparation does not change queue or charge ownership");
    }
    ok (second.queue_usage.empty (),
        "discard removes the uncommitted destination queue entry");
    second.queue_usage["debug"].cur_run_jobs = 3;
    {
        Job::move_t move (job);
        ok (move.prepare (&second, "debug") == 0,
            "prepare into an existing destination entry");
    }
    ok (second.queue_usage.size () == 1
        && second.queue_usage.at ("debug").cur_run_jobs == 3,
        "discard preserves an existing destination entry and its usage");
    Job::move_t invalid (job);
    ok (invalid.prepare (nullptr, "debug") == -1 && errno == EINVAL,
        "preparation rejects a null destination");
    job.release_active ();
    job.release_sched_jobs ();
    job.release_sched_resources ();
    ok (empty_usage (first), "discard leaves original charges releasable");
}


static void test_prepared_commit ()
{
    Association assoc = {};
    Job job;
    const std::string queue (128, 'q');

    init_job (job);
    job.charge_active (&assoc);
    job.charge_sched (&assoc, "batch");
    job.resources["node"] = 20;
    job.resources["core"] = 80;
    Job::move_t move (job);
    ok (move.prepare (&assoc, queue) == 0,
        "prepare a long queue name within the same association");
    alloc_failed = false;
    alloc_fail_after = 0;
    bool freed = move.commit ();
    alloc_fail_after = -1;
    ok (freed && !alloc_failed, "commit frees usage without allocating");
    ok (job.queue == queue && assoc.cur_active_jobs == 1
        && assoc.cur_sched_jobs == 1
        && assoc.queue_usage.at ("batch").cur_sched_nodes == 0
        && assoc.queue_usage.at (queue).cur_sched_nodes == 2
        && assoc.queue_usage.at (queue).cur_sched_cores == 8,
        "same-association commit preserves charge snapshots and totals");
    alloc_failed = false;
    alloc_fail_after = 0;
    int rc = move.prepare (&assoc, job.queue);
    freed = rc == 0 && move.commit ();
    alloc_fail_after = -1;
    ok (rc == 0 && !freed && !alloc_failed,
        "repeated prepared move is allocation-free");
    job.release_sched_resources ();
    ok (move.prepare (&assoc, "batch") == 0 && move.commit (),
        "prepared move also supports a remaining SCHED jobs-only charge");
    ok (assoc.queue_usage.at ("batch").cur_sched_jobs == 1
        && assoc.queue_usage.at ("batch").cur_sched_nodes == 0,
        "jobs-only move does not recreate released resources");
    job.release_active ();
    job.release_sched_jobs ();
    ok (empty_usage (assoc), "prepared and partial moves release cleanly");
}


// Walk all C++ allocations, including long strings, the hash node and buckets.
// Each failed attempt must preserve the old charges and query-visible entries.
static void test_move_allocation_failures ()
{
    const std::string queue (128, 'q');
    bool reached_success = false;
    int failures = 0;

    for (int fail_after = 0; fail_after < 32; fail_after++) {
        Association first = {};
        Association second = {};
        Job job;
        init_job (job);
        job.charge_active (&first);
        job.charge_sched (&first, "batch");
        Job::move_t move (job);
        alloc_failed = false;
        alloc_fail_after = fail_after;
        int rc = move.prepare (&second, queue);
        if (rc == 0)
            rc = move.commit () ? 1 : 0;
        int saved_errno = errno;
        alloc_fail_after = -1;
        if (alloc_failed) {
            failures++;
            ok (rc == -1 && saved_errno == ENOMEM,
                "allocation %d failure is reported", fail_after);
            ok (job.queue == "batch" && job.active_charged ()
                && job.sched_jobs_charged () && job.sched_resources_charged ()
                && first.cur_active_jobs == 1 && first.cur_sched_jobs == 1
                && first.queue_usage.size () == 1
                && first.queue_usage.at ("batch").cur_sched_nodes == 2
                && first.queue_usage.at ("batch").cur_sched_cores == 8
                && empty_usage (second) && second.queue_usage.empty (),
                "allocation %d failure preserves all recorded state",
                fail_after);
        } else {
            ok (rc == 1 && job.queue == queue,
                "move succeeds once all preparation allocations succeed");
            reached_success = true;
        }
        job.release_active ();
        job.release_sched_jobs ();
        job.release_sched_resources ();
        ok (empty_usage (first) && empty_usage (second),
            "allocation attempt %d leaves balanced cleanup", fail_after);
        if (reached_success)
            break;
    }
    ok (failures > 0 && reached_success,
        "allocation coverage reaches both failure and success");
}


// Walk the allocations of a held job's move, including the reservation in the
// destination's list of held jobs. Each failed attempt must leave the job held
// under its original association.
static void test_held_move_allocation_failures ()
{
    const std::string queue (128, 'q');
    bool reached_success = false;
    int failures = 0;

    for (int fail_after = 0; fail_after < 32; fail_after++) {
        Association first = {};
        Association second = {};
        Job job;
        init_job (job);
        job.queue = "batch";
        job.charge_active (&first);
        job.hold (&first);
        Job::move_t move (job);
        alloc_failed = false;
        alloc_fail_after = fail_after;
        int rc = move.prepare (&second, queue);
        if (rc == 0)
            rc = move.commit () ? 1 : 0;
        int saved_errno = errno;
        alloc_fail_after = -1;
        if (alloc_failed) {
            failures++;
            ok (rc == -1 && saved_errno == ENOMEM,
                "held allocation %d failure is reported", fail_after);
            ok (job.queue == "batch" && job.held_assoc () == &first
                && first.held_jobs.size () == 1
                && first.held_jobs.front () == &job
                && second.held_jobs.empty ()
                && job.active_assoc () == &first
                && first.cur_active_jobs == 1 && empty_usage (second),
                "held allocation %d failure preserves held membership",
                fail_after);
        } else {
            ok (rc == 0 && job.queue == queue
                && job.held_assoc () == &second
                && first.held_jobs.empty ()
                && second.held_jobs.size () == 1
                && second.held_jobs.front () == &job
                && job.active_assoc () == &second,
                "held move succeeds once all preparation allocations succeed");
            reached_success = true;
        }
        job.unhold ();
        job.release_active ();
        ok (first.held_jobs.empty () && second.held_jobs.empty ()
            && empty_usage (first) && empty_usage (second),
            "held allocation attempt %d leaves balanced cleanup", fail_after);
        if (reached_success)
            break;
    }
    ok (failures > 0 && reached_success,
        "held allocation coverage reaches both failure and success");
}


int main (int argc, char *argv[])
{
    plan (NO_PLAN);
    test_active_charge_lifecycle ();
    test_active_moves ();
    test_bank_move ();
    test_combined_usage_moves ();
    test_move_without_usage ();
    test_discard_prepared_move ();
    test_prepared_commit ();
    test_move_allocation_failures ();
    test_held_move_allocation_failures ();
    done_testing ();
    return 0;
}

/*
 * vi:tabstop=4 shiftwidth=4 expandtab
 */
