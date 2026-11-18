/************************************************************\
 * Copyright 2025 Lawrence Livermore National Security, LLC
 * (c.f. AUTHORS, NOTICE.LLNS, COPYING)
 *
 * This file is part of the Flux resource manager framework.
 * For details, see https://github.com/flux-framework.
 *
 * SPDX-License-Identifier: LGPL-3.0
\************************************************************/

#include <cerrno>
#include <new>

#include "accounting.hpp"

int Job::count_resources (json_t *jobspec)
{
    jj_counts counts;
    if (jj_get_counts_json (jobspec, counts) < 0)
        return -1;

    // after a successful parse the node, slot, and core keys are
    // guaranteed to be present in the map with counts of at least 1
    resources.swap (counts.counts);
    return 0;
}


void Job::add_dep (const std::string &dep)
{
    deps.push_back (dep);
}


bool Job::contains_dep (const std::string &dep) const
{
    return std::find (deps.begin (), deps.end (), dep) != deps.end ();
}


void Job::remove_dep (const std::string &dep)
{
    deps.erase (std::remove(deps.begin (), deps.end (), dep), deps.end ());
}


bool Job::charge_sched (Association *assoc, const std::string &queue)
{
    if (sched_charge.jobs || sched_charge.resources)
        return false;

    sched_charge.assoc = assoc;
    sched_charge.queue = queue;
    sched_charge.nodes = nnodes ();
    sched_charge.cores = ncores ();
    sched_charge.jobs = true;
    sched_charge.resources = true;
    this->queue = queue;

    assoc->cur_sched_jobs++;
    assoc->queue_usage[queue].cur_sched_jobs++;
    assoc->queue_usage[queue].cur_sched_nodes += sched_charge.nodes;
    assoc->queue_usage[queue].cur_sched_cores += sched_charge.cores;

    return true;
}


bool Job::release_sched_jobs ()
{
    if (!sched_charge.jobs)
        return false;

    sched_charge.assoc->cur_sched_jobs--;
    sched_charge.assoc->queue_usage[sched_charge.queue].cur_sched_jobs--;
    sched_charge.jobs = false;
    if (!sched_charge.resources)
        sched_charge = SchedCharge ();

    return true;
}


bool Job::release_sched_resources ()
{
    if (!sched_charge.resources)
        return false;

    sched_charge.assoc->queue_usage[sched_charge.queue].cur_sched_nodes -=
        sched_charge.nodes;
    sched_charge.assoc->queue_usage[sched_charge.queue].cur_sched_cores -=
        sched_charge.cores;
    sched_charge.resources = false;
    if (!sched_charge.jobs)
        sched_charge = SchedCharge ();

    return true;
}


bool Job::move_sched (Association *assoc, const std::string &queue)
{
    bool sched_jobs_charged = sched_charge.jobs;
    bool sched_resources_charged = sched_charge.resources;
    bool sched_usage_freed = false;
    int nodes = sched_charge.nodes;
    int cores = sched_charge.cores;

    if (sched_charge.assoc == assoc && sched_charge.queue == queue) {
        this->queue = queue;
        return false;
    }
    if (!sched_jobs_charged && !sched_resources_charged) {
        this->queue = queue;
        return false;
    }

    if (sched_jobs_charged)
        sched_usage_freed = release_sched_jobs ();
    if (sched_resources_charged)
        sched_usage_freed = release_sched_resources () || sched_usage_freed;

    this->queue = queue;

    sched_charge.assoc = assoc;
    sched_charge.queue = queue;
    sched_charge.nodes = nodes;
    sched_charge.cores = cores;
    sched_charge.jobs = sched_jobs_charged;
    sched_charge.resources = sched_resources_charged;

    if (sched_jobs_charged) {
        assoc->cur_sched_jobs++;
        assoc->queue_usage[queue].cur_sched_jobs++;
    }
    if (sched_resources_charged) {
        assoc->queue_usage[queue].cur_sched_nodes += sched_charge.nodes;
        assoc->queue_usage[queue].cur_sched_cores += sched_charge.cores;
    }

    return sched_usage_freed;
}


bool Job::charge_active (Association *assoc)
{
    if (m_active_assoc)
        return false;

    m_active_assoc = assoc;
    assoc->cur_active_jobs++;
    return true;
}


bool Job::release_active ()
{
    if (!m_active_assoc)
        return false;

    m_active_assoc->cur_active_jobs--;
    m_active_assoc = nullptr;
    return true;
}


Job::move_t::~move_t ()
{
    // Preparation may create a query-visible entry, but no charge owns it
    // until commit. Discard it if the external association update fails.
    if (m_inserted)
        m_assoc->queue_usage.erase (m_sched_queue);
}


int Job::move_t::prepare (Association *assoc, const std::string &queue)
{
    if (!assoc || m_ready) {
        errno = EINVAL;
        return -1;
    }

    const SchedCharge &charge = m_job.sched_charge;
    m_assoc = assoc;
    m_queue_changed = m_job.queue != queue;
    m_sched_move = (charge.jobs || charge.resources)
                  && (charge.assoc != assoc || charge.queue != queue);
    m_hold_move = m_job.m_held_assoc && m_job.m_held_assoc != assoc;
    try {
        if (m_queue_changed)
            m_queue = queue;
        // reserving capacity is not a logical change; it lets commit ()
        // insert the job into the destination's held jobs without allocating
        if (m_hold_move)
            assoc->held_jobs.reserve (assoc->held_jobs.size () + 1);
        if (m_sched_move) {
            m_sched_queue = queue;
            auto old = charge.assoc->queue_usage.find (charge.queue);
            if (old == charge.assoc->queue_usage.end ()) {
                errno = EINVAL;
                return -1;
            }
            m_old_usage = &old->second;
            auto dest = assoc->queue_usage.find (queue);
            if (dest == assoc->queue_usage.end ()) {
                // The last allocating operation: no subsequent failure can
                // leave this entry behind without the destructor owning it.
                dest = assoc->queue_usage.emplace (queue, QueueUsage ()).first;
                m_inserted = true;
            }
            // References survive an unordered_map rehash, including when
            // the old and destination queues belong to the same association.
            m_new_usage = &dest->second;
        }
    } catch (const std::bad_alloc &) {
        errno = ENOMEM;
        return -1;
    } catch (...) {
        errno = EINVAL;
        return -1;
    }
    m_ready = true;
    return 0;
}


bool Job::move_t::commit () noexcept
{
    if (!m_ready)
        return false;

    bool usage_freed = m_sched_move;
    SchedCharge &charge = m_job.sched_charge;
    if (m_sched_move) {
        if (charge.jobs) {
            charge.assoc->cur_sched_jobs--;
            m_old_usage->cur_sched_jobs--;
            m_assoc->cur_sched_jobs++;
            m_new_usage->cur_sched_jobs++;
        }
        if (charge.resources) {
            m_old_usage->cur_sched_nodes -= charge.nodes;
            m_old_usage->cur_sched_cores -= charge.cores;
            m_new_usage->cur_sched_nodes += charge.nodes;
            m_new_usage->cur_sched_cores += charge.cores;
        }
        charge.assoc = m_assoc;
        charge.queue.swap (m_sched_queue);
    }
    // only SCHED usage can free room for a held job
    if (m_job.m_active_assoc && m_job.m_active_assoc != m_assoc) {
        m_job.m_active_assoc->cur_active_jobs--;
        m_assoc->cur_active_jobs++;
        m_job.m_active_assoc = m_assoc;
    }
    if (m_queue_changed)
        m_job.queue.swap (m_queue);
    if (m_hold_move)
        m_job.move_hold (m_assoc);
    m_inserted = false;
    m_ready = false;
    return usage_freed;
}


int Job::move_usage (Association *assoc, const std::string &queue)
{
    move_t move (*this);

    if (move.prepare (assoc, queue) < 0)
        return -1;
    return move.commit () ? 1 : 0;
}


bool Job::hold (Association *assoc)
{
    if (m_held_assoc)
        return false;

    assoc->held_jobs.push_back (this);
    m_held_assoc = assoc;
    return true;
}


bool Job::unhold ()
{
    if (!m_held_assoc)
        return false;

    std::vector<Job *> &held_jobs = m_held_assoc->held_jobs;
    held_jobs.erase (std::remove (held_jobs.begin (), held_jobs.end (), this),
                     held_jobs.end ());
    m_held_assoc = nullptr;
    return true;
}


bool Job::move_hold (Association *assoc)
{
    if (!m_held_assoc || m_held_assoc == assoc)
        return false;

    unhold ();
    return hold (assoc);
}
