/************************************************************\
 * Copyright 2026 Lawrence Livermore National Security, LLC
 * (c.f. AUTHORS, NOTICE.LLNS, COPYING)
 *
 * This file is part of the Flux resource manager framework.
 * For details, see https://github.com/flux-framework.
 *
 * SPDX-License-Identifier: LGPL-3.0
\************************************************************/

// Test-only, one-shot C++ allocation failure.
#ifndef ALLOC_FAIL_HPP
#define ALLOC_FAIL_HPP

// Fail after this many allocations; -1 disables injection. A failure resets
// the counter so exception reporting and cleanup can allocate normally.
extern int alloc_fail_after;
extern bool alloc_failed;

#endif // ALLOC_FAIL_HPP

/*
 * vi:tabstop=4 shiftwidth=4 expandtab
 */
