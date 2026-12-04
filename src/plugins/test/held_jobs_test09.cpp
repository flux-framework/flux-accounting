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

#include <vector>

#include "src/plugins/accounting.hpp"
#include "src/common/libtap/tap.h"

// return true if assoc's held_jobs list holds exactly the jobs in expected,
// in the same order
static bool held_jobs_are (const Association &assoc,
                           const std::vector<Job *> &expected)
{
    return assoc.held_jobs == expected;
}


/*
 * A Job can be added to an association's held_jobs list once, and removed
 * from it once; repeated calls do nothing.
 */
static void test_hold_and_unhold ()
{
    Association first = {};
    Association second = {};
    Job job;

    job.id = 1;
    ok (!job.is_held (), "new job is not held");
    ok (job.held_assoc () == nullptr, "new job has no holding association");
    ok (job.hold (&first), "job is held");
    ok (job.is_held (), "job records that it is held");
    ok (job.held_assoc () == &first, "job records its holding association");
    ok (held_jobs_are (first, {&job}),
        "association's held_jobs list points at the job");
    ok (!job.hold (&first), "repeated hold is a no-op");
    ok (held_jobs_are (first, {&job}),
        "repeated hold does not add the job twice");
    ok (!job.hold (&second),
        "holding under another association requires a move");
    ok (held_jobs_are (second, {}),
        "failed hold does not add the job to another association");
    ok (job.unhold (), "job is unheld");
    ok (!job.is_held (), "unheld job is not held");
    ok (job.held_assoc () == nullptr, "unheld job has no holding association");
    ok (held_jobs_are (first, {}), "association no longer holds the job");
    ok (!job.unhold (), "repeated unhold is a no-op");
}


/*
 * A Job that was never held cannot be unheld or moved.
 */
static void test_never_held ()
{
    Association assoc = {};
    Job job;

    job.id = 1;
    ok (!job.unhold (), "unholding a job that was never held is a no-op");
    ok (!job.move_hold (&assoc), "moving a job that is not held is a no-op");
    ok (!job.is_held (), "failed move does not hold the job");
    ok (held_jobs_are (assoc, {}),
        "failed move does not add the job to the association");
}


/*
 * Unholding one job leaves the other held jobs in the list, in the order they
 * were held.
 */
static void test_unhold_keeps_others ()
{
    Association assoc = {};
    Job one;
    Job two;
    Job three;

    one.id = 1;
    two.id = 2;
    three.id = 3;
    one.hold (&assoc);
    two.hold (&assoc);
    three.hold (&assoc);
    ok (held_jobs_are (assoc, {&one, &two, &three}),
        "jobs are listed in the order they were held");

    ok (two.unhold (), "middle job is unheld");
    ok (held_jobs_are (assoc, {&one, &three}),
        "other jobs stay held, in order");
    ok (one.is_held () && three.is_held (),
        "other jobs still record that they are held");
    ok (assoc.held_jobs[0]->id == 1 && assoc.held_jobs[1]->id == 3,
        "remaining entries still point at the right jobs");

    one.unhold ();
    three.unhold ();
    ok (held_jobs_are (assoc, {}), "association holds no jobs");
}


/*
 * Moving a held job removes it from its old association's list and appends it
 * to the new association's list. Moving it to the association that already
 * holds it does nothing.
 */
static void test_move_hold ()
{
    Association first = {};
    Association second = {};
    Job one;
    Job two;
    Job three;

    one.id = 1;
    two.id = 2;
    three.id = 3;
    one.hold (&first);
    two.hold (&first);
    three.hold (&second);

    ok (two.move_hold (&second), "held job moves to another association");
    ok (two.held_assoc () == &second, "moved job records its new association");
    ok (held_jobs_are (first, {&one}),
        "moved job is removed from its old association");
    ok (held_jobs_are (second, {&three, &two}),
        "moved job is appended to its new association");
    ok (!two.move_hold (&second),
        "moving to the association that holds the job is a no-op");
    ok (held_jobs_are (second, {&three, &two}),
        "no-op move does not change the held_jobs list");

    ok (two.unhold (), "moved job is unheld");
    ok (held_jobs_are (second, {&three}),
        "unhold removes the job from its new association");
    one.unhold ();
    three.unhold ();
    ok (held_jobs_are (first, {}) && held_jobs_are (second, {}),
        "associations hold no jobs");
}


int main (int argc, char *argv[])
{
    plan (NO_PLAN);
    test_hold_and_unhold ();
    test_never_held ();
    test_unhold_keeps_others ();
    test_move_hold ();
    done_testing ();
    return 0;
}

/*
 * vi:tabstop=4 shiftwidth=4 expandtab
 */
