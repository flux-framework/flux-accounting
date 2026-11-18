/************************************************************\
 * Copyright 2025 Lawrence Livermore National Security, LLC
 * (c.f. AUTHORS, NOTICE.LLNS, COPYING)
 *
 * This file is part of the Flux resource manager framework.
 * For details, see https://github.com/flux-framework.
 *
 * SPDX-License-Identifier: LGPL-3.0
\************************************************************/

// header file for the Job class
extern "C" {
#if HAVE_CONFIG_H
#include "config.h"
#endif
#include <flux/core.h>
#include <flux/jobtap.h>
#include <jansson.h>
}

#ifndef JOB_H
#define JOB_H

#include <vector>
#include <string>
#include <map>
#include <iterator>
#include <sstream>
#include <algorithm>

// custom job resource counting file
#include "jj.hpp"

class Association;
class QueueUsage;

struct SchedCharge {
    Association *assoc = nullptr;
    std::string queue;
    int nodes = 0;
    int cores = 0;
    bool jobs = false;
    bool resources = false;
};

class Job {
public:
    // attributes
    flux_jobid_t id = 0;           // the ID of the job
    std::vector<std::string> deps; // any dependencies on job
    // the total amount of each resource type requested, keyed by type
    // name such as node or core. Populated by count_resources ()
    std::map<std::string, int> resources;
    std::string queue;             // queue the job is currently assigned to
    double fairshare = -1.0;       // fair-share value associated with this job

    // constructor
    Job () = default;
    // a Job records its charges and held-job membership as pointers to
    // associations, so a copy would double-count them; Jobs cannot be copied
    // or moved (declaring the copy operations suppresses the move operations)
    Job (const Job &) = delete;
    Job &operator= (const Job &) = delete;

    // methods
    // count the resources requested for a job
    int count_resources (json_t *jobspec);

    // look up the total count requested for a resource type. Returns 0
    // if the job did not request the type
    int get_resource (const std::string &type) const
    {
        return resource_count (resources, type);
    }

    // convenience accessors for the resource types currently tracked by
    // the plugin's limits
    int nnodes () const { return get_resource ("node"); }
    int ncores () const { return get_resource ("core"); }

    // charge or release this job's SCHED usage
    bool charge_sched (Association *assoc, const std::string &queue);
    bool release_sched_jobs ();
    bool release_sched_resources ();
    bool sched_jobs_charged () const { return sched_charge.jobs; }
    bool sched_resources_charged () const { return sched_charge.resources; }

    // charge, release, or move this job's association usage
    bool charge_active (Association *assoc);
    bool release_active ();
    // return whether this job has an "active" usage charge
    bool active_charged () const { return m_active_assoc != nullptr; }
    // return the association holding this job's active charge, or nullptr
    const Association *active_assoc () const { return m_active_assoc; }
    // move this job's active and SCHED usage, and its held-job membership,
    // to assoc and set its queue; return -1 on failure, 0 on success, or 1
    // if SCHED usage was freed
    int move_usage (Association *assoc, const std::string &queue);

    // Prepare a transfer of usage and held-job membership before changing
    // external association ownership. The Job and associations must remain
    // unchanged until commit/destruction; in particular, do not invoke
    // callbacks while a move is prepared.
    class move_t {
    public:
        explicit move_t (Job &job) : m_job (job) {}
        ~move_t ();
        move_t (const move_t &) = delete;
        move_t &operator= (const move_t &) = delete;

        // Failure leaves the Job and association usage unchanged.
        int prepare (Association *assoc, const std::string &queue);
        // Commit a successful preparation; return whether SCHED usage was
        // freed.
        bool commit () noexcept;

    private:
        Job &m_job;
        Association *m_assoc = nullptr;
        QueueUsage *m_old_usage = nullptr;
        QueueUsage *m_new_usage = nullptr;
        std::string m_queue;
        std::string m_sched_queue;
        bool m_queue_changed = false;
        bool m_sched_move = false;
        bool m_hold_move = false;
        bool m_inserted = false;
        bool m_ready = false;
    };

    // add a dependency to the job's list of dependencies
    void add_dep (const std::string &dep);

    // determine if a job contains a certain dependency
    bool contains_dep (const std::string &dep) const;

    // remove a job dependency from a job's list of dependencies
    void remove_dep (const std::string &dep);

    // add this job to, remove it from, or move it between associations'
    // lists of held jobs
    bool hold (Association *assoc);
    bool unhold ();
    bool move_hold (Association *assoc);
    // return whether this job is in an association's list of held jobs
    bool is_held () const { return m_held_assoc != nullptr; }
    // return the association holding this job, or nullptr
    const Association *held_assoc () const { return m_held_assoc; }

private:
    // move only SCHED usage; callers use move_usage () so that active usage
    // always moves with it
    bool move_sched (Association *assoc, const std::string &queue);

    SchedCharge sched_charge;
    // the association holding this job's active charge
    Association *m_active_assoc = nullptr;
    // the association whose held_jobs list points at this job; only the
    // aux Job is held, and it must be unheld before it is freed
    Association *m_held_assoc = nullptr;
};

#endif // JOB_H
