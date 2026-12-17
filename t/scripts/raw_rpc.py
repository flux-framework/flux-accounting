#!/usr/bin/env python3
###############################################################
# Copyright 2026 Lawrence Livermore National Security, LLC
# (c.f. AUTHORS, NOTICE.LLNS, COPYING)
#
# This file is part of the Flux resource manager framework.
# For details, see https://github.com/flux-framework.
#
# SPDX-License-Identifier: LGPL-3.0
###############################################################
#
# Send a request with a raw (unparsed) payload string to a topic and print
# the response or error. Exit 0 on a successful response, 1 on an error
# response. Unlike "flux account", this sends the payload byte-for-byte, so
# it can carry JSON that the Python json module would not produce, such as
# an escaped lone surrogate.
#
# Usage: raw_rpc.py TOPIC [PAYLOAD]
import sys

import flux

topic = sys.argv[1]
payload = sys.argv[2] if len(sys.argv) > 2 else None
try:
    print(flux.Flux().rpc(topic, payload).get())
except OSError as exc:
    print(exc.strerror)
    sys.exit(1)
