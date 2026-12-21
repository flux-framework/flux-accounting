/************************************************************\
 * Copyright 2026 Lawrence Livermore National Security, LLC
 * (c.f. AUTHORS, NOTICE.LLNS, COPYING)
 *
 * This file is part of the Flux resource manager framework.
 * For details, see https://github.com/flux-framework.
 *
 * SPDX-License-Identifier: LGPL-3.0
\************************************************************/

#include <cerrno>
#include <cstring>

#include "src/plugins/accounting.hpp"

extern "C" int __real_flux_jobtap_job_aux_set (flux_plugin_t *p,
                                              flux_jobid_t id,
                                              const char *name,
                                              void *value,
                                              flux_free_f destroy);

static bool fail_bank_info (flux_plugin_t *p,
                            flux_jobid_t id,
                            const char *name,
                            Association *assoc)
{
    const char *failure = nullptr;

    if (!assoc || !name || strcmp (name, "mf_priority:bank_info") != 0
        || flux_plugin_conf_unpack (p, "{s?s}", "fail-bank-info", &failure) < 0
        || !failure)
        return false;
    if (strcmp (failure, "placeholder") == 0)
        return assoc->is_dne ();
    if (strcmp (failure, "transfer") == 0 && !assoc->is_dne ()) {
        void *old = flux_jobtap_job_aux_get (p, id, name);
        return old && old != assoc;
    }
    return false;
}

// --wrap redirects calls from the check-only plugin to this function.
extern "C" int __wrap_flux_jobtap_job_aux_set (flux_plugin_t *p,
                                              flux_jobid_t id,
                                              const char *name,
                                              void *value,
                                              flux_free_f destroy)
{
    if (fail_bank_info (p, id, name, static_cast<Association *> (value))) {
        // aux_set () deletes the old item before allocating its replacement.
        (void) __real_flux_jobtap_job_aux_set (p, id, name, NULL, NULL);
        errno = ENOMEM;
        return -1;
    }
    return __real_flux_jobtap_job_aux_set (p, id, name, value, destroy);
}

/*
 * vi:tabstop=4 shiftwidth=4 expandtab
 */
