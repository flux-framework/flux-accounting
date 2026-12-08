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
#include <jansson.h>

static int new_cb (flux_plugin_t *p,
                   const char *topic,
                   flux_plugin_arg_t *args,
                   void *arg)
{
    int state;
    int rc = -1;
    json_t *resources;
    json_t *node;

    if (flux_plugin_arg_unpack (args,
                                FLUX_PLUGIN_ARG_IN,
                                "{s:i,s:{s:o}}",
                                "state", &state,
                                "jobspec", "resources", &resources) < 0)
        return -1;
    if (state != FLUX_JOB_STATE_NEW)
        return 0;

    // The test submits a single node resource with a count of one.
    if (!(node = json_copy (json_array_get (resources, 0))))
        return -1;
    if (json_object_set_new (node, "count", json_integer (2)) == 0)
        rc = flux_jobtap_jobspec_update_pack (p, "{s:[O]}", "resources", node);
    json_decref (node);
    return rc;
}

int flux_plugin_init (flux_plugin_t *p)
{
    return flux_plugin_add_handler (p, "job.new", new_cb, NULL);
}

/*
 * vi:tabstop=4 shiftwidth=4 expandtab
 */
