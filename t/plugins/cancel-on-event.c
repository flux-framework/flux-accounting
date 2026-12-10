/************************************************************\
 * Copyright 2026 Lawrence Livermore National Security, LLC
 * (c.f. AUTHORS, NOTICE.LLNS, COPYING)
 *
 * This file is part of the Flux resource manager framework.
 * For details, see https://github.com/flux-framework.
 *
 * SPDX-License-Identifier: LGPL-3.0
\************************************************************/

#include <flux/core.h>
#include <flux/jobtap.h>

static int new_cb (flux_plugin_t *p,
                   const char *topic,
                   flux_plugin_arg_t *args,
                   void *arg)
{
    return flux_jobtap_job_subscribe (p, FLUX_JOBTAP_CURRENT_JOB);
}

static int cancel_cb (flux_plugin_t *p,
                      const char *topic,
                      flux_plugin_arg_t *args,
                      void *arg)
{
    flux_jobid_t target = FLUX_JOBID_ANY;
    flux_jobid_t id;

    if (flux_plugin_conf_unpack (p, "{s?I}", "id", &target) < 0
        || flux_plugin_arg_unpack (args, FLUX_PLUGIN_ARG_IN, "{s:I}",
                                   "id", &id) < 0)
        return -1;
    if (target != FLUX_JOBID_ANY && target != id)
        return 0;
    return flux_jobtap_raise_exception (p,
                                        FLUX_JOBTAP_CURRENT_JOB,
                                        "cancel-on-event",
                                        0,
                                        "cancel job in %s",
                                        topic);
}

int flux_plugin_init (flux_plugin_t *p)
{
    const char *topic;

    if (flux_plugin_conf_unpack (p, "{s:s}", "topic", &topic) < 0
        || flux_plugin_add_handler (p, "job.new", new_cb, NULL) < 0)
        return -1;
    return flux_plugin_add_handler (p, topic, cancel_cb, NULL);
}

/*
 * vi:tabstop=4 shiftwidth=4 expandtab
 */
