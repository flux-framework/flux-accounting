/************************************************************\
 * Copyright 2026 Lawrence Livermore National Security, LLC
 * (c.f. AUTHORS, NOTICE.LLNS, COPYING)
 *
 * This file is part of the Flux resource manager framework.
 * For details, see https://github.com/flux-framework.
 *
 * SPDX-License-Identifier: LGPL-3.0
\************************************************************/

#include "alloc_fail.hpp"

#include <cstdlib>
#include <new>

int alloc_fail_after = -1;
bool alloc_failed = false;

void *operator new (std::size_t size)
{
    if (alloc_fail_after == 0) {
        alloc_fail_after = -1;
        alloc_failed = true;
        throw std::bad_alloc ();
    }
    if (alloc_fail_after > 0)
        alloc_fail_after--;
    if (void *ptr = std::malloc (size ? size : 1))
        return ptr;
    throw std::bad_alloc ();
}

void operator delete (void *ptr) noexcept
{
    std::free (ptr);
}

void *operator new[] (std::size_t size)
{
    return ::operator new (size);
}

void operator delete[] (void *ptr) noexcept
{
    ::operator delete (ptr);
}

#if __cplusplus >= 201402L
void operator delete (void *ptr, std::size_t) noexcept
{
    ::operator delete (ptr);
}

void operator delete[] (void *ptr, std::size_t) noexcept
{
    ::operator delete (ptr);
}
#endif

/*
 * vi:tabstop=4 shiftwidth=4 expandtab
 */
