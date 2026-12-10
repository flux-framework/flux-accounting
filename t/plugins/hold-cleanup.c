/************************************************************\
 * Copyright 2026 Lawrence Livermore National Security, LLC
 * (c.f. AUTHORS, NOTICE.LLNS, COPYING)
 *
 * This file is part of the Flux resource manager framework.
 * For details, see https://github.com/flux-framework.
 *
 * SPDX-License-Identifier: LGPL-3.0
\************************************************************/

/* Hold the job given by the "id" config key in CLEANUP state by starting an
 * epilog when it enters CLEANUP. The epilog finishes, letting the job become
 * inactive, when a "job-manager.hold-cleanup.release" request is sent.
 * The remove-dependency service lets tests move the target out of DEPEND
 * before accounting tries to release it.
 */

#include <errno.h>
#include <flux/core.h>
#include <flux/jobtap.h>

static const char *description = "hold-cleanup";

static int cleanup_cb (flux_plugin_t *p,
                       const char *topic,
                       flux_plugin_arg_t *args,
                       void *arg)
{
    flux_jobid_t target;
    flux_jobid_t id;

    if (flux_plugin_conf_unpack (p, "{s:I}", "id", &target) < 0
        || flux_plugin_arg_unpack (args, FLUX_PLUGIN_ARG_IN, "{s:I}",
                                   "id", &id) < 0)
        return -1;
    if (id != target)
        return 0;
    return flux_jobtap_epilog_start (p, description);
}

static void release_cb (flux_t *h,
                        flux_msg_handler_t *mh,
                        const flux_msg_t *msg,
                        void *arg)
{
    flux_plugin_t *p = arg;
    flux_jobid_t id;

    if (flux_request_unpack (msg, NULL, "{s:I}", "id", &id) < 0
        || flux_jobtap_epilog_finish (p, id, description, 0) < 0) {
        if (flux_respond_error (h, msg, errno, NULL) < 0)
            flux_log_error (h, "hold-cleanup: flux_respond_error");
        return;
    }
    if (flux_respond (h, msg, NULL) < 0)
        flux_log_error (h, "hold-cleanup: flux_respond");
}

static void remove_dependency_cb (flux_t *h,
                                  flux_msg_handler_t *mh,
                                  const flux_msg_t *msg,
                                  void *arg)
{
    flux_plugin_t *p = arg;
    flux_jobid_t id;
    const char *dep;

    if (flux_plugin_conf_unpack (p, "{s:I}", "id", &id) < 0) {
        errno = EINVAL;
        goto error;
    }
    if (flux_request_unpack (msg, NULL, "{s:s}", "description", &dep) < 0
        || flux_jobtap_dependency_remove (p, id, dep) < 0)
        goto error;
    if (flux_respond (h, msg, NULL) < 0)
        flux_log_error (h, "hold-cleanup: flux_respond");
    return;
error:
    if (flux_respond_error (h, msg, errno, NULL) < 0)
        flux_log_error (h, "hold-cleanup: flux_respond_error");
}

static const struct flux_plugin_handler tab[] = {
    { "job.state.cleanup", cleanup_cb, NULL },
    { 0 },
};

int flux_plugin_init (flux_plugin_t *p)
{
    // the plugin name is used in the service topic, so set it before
    // registering the service
    if (flux_plugin_register (p, "hold-cleanup", tab) < 0)
        return -1;
    if (flux_jobtap_service_register (p, "remove-dependency",
                                      remove_dependency_cb, p) < 0)
        return -1;
    return flux_jobtap_service_register (p, "release", release_cb, p);
}

/*
 * vi:tabstop=4 shiftwidth=4 expandtab
 */
