#!/bin/bash

test_description='validate job size against per-association queue limits'

. `dirname $0`/sharness.sh

mkdir -p config

MULTI_FACTOR_PRIORITY=${FLUX_BUILD_DIR}/src/plugins/.libs/mf_priority.so
SUBMIT_AS=${SHARNESS_TEST_SRCDIR}/scripts/submit_as.py
DB=$(pwd)/FluxAccountingTest.db

export TEST_UNDER_FLUX_CORES_PER_RANK=2
test_under_flux 2 job -o,--config-path=$(pwd)/config -Slog-stderr-level=1
cleanup flux cancel --all --user=all --quiet

test_expect_success 'configure Flux with the test queues and guest access' '
	cat >config/queues.toml <<-EOF &&
	[queues.pbatch]
	[queues.pdebug]
	[exec.testexec]
	allow-guests = true
	EOF
	flux config reload &&
	flux queue start --all &&
	flux queue stop --queue=pbatch
'

test_expect_success 'set up accounting with one node and one core per association in pdebug' '
	flux account -p "${DB}" create-db &&
	flux account-service -p "${DB}" -t &&
	flux account add-bank root 1 &&
	flux account add-bank --parent-bank=root A 1 &&
	flux account add-queue pbatch --max-sched-nodes-per-assoc=1 &&
	flux account add-queue pdebug \
		--max-sched-nodes-per-assoc=1 --max-sched-cores-per-assoc=1 &&
	flux account add-user --username=user1 --userid=50001 --bank=A \
		--queues=pbatch,pdebug --max-nodes=2 --max-cores=128 &&
	flux jobtap load -r .priority-default "${MULTI_FACTOR_PRIORITY}" \
		"config=$(flux account export-json)"
'

test_expect_success 'a job requesting exactly the queue core cap can run' '
	jobid=$(flux python "${SUBMIT_AS}" 50001 \
		--queue=pdebug -N1 -n1 sleep inf) &&
	flux job wait-event -t 5 "${jobid}" alloc &&
	flux cancel "${jobid}" &&
	flux job wait-event -t 5 "${jobid}" clean
'

test_expect_success 'a job exceeding only the queue core cap is rejected at submission' '
	test_must_fail flux python "${SUBMIT_AS}" 50001 \
		--queue=pdebug -N1 -n2 true >core-limit.out 2>&1 &&
	grep -F "job size (2 core(s)) is greater than max resources limit" \
		core-limit.out &&
	grep -F "configured for queue (1 core(s))" core-limit.out
'

test_expect_success 'a job exceeding only the queue node cap is rejected at submission' '
	test_must_fail flux python "${SUBMIT_AS}" 50001 \
		--queue=pbatch -N2 -n2 true >node-limit.out 2>&1 &&
	grep -F "job size (2 node(s)) is greater than max resources limit" \
		node-limit.out &&
	grep -F "configured for queue (1 node(s))" node-limit.out
'

test_expect_success 'a job exceeding both queue caps gets the node-limit error' '
	test_must_fail flux python "${SUBMIT_AS}" 50001 \
		--queue=pdebug -N2 -n2 true >both-limits.out 2>&1 &&
	grep -F "job size (2 node(s)) is greater than max resources limit" \
		both-limits.out &&
	grep -F "configured for queue (1 node(s))" both-limits.out
'

test_expect_success 'queue move is rejected when the job exceeds the destination core cap' '
	jobid=$(flux python "${SUBMIT_AS}" 50001 \
		--queue=pbatch -N1 -n2 sleep inf) &&
	flux job wait-event -t 5 "${jobid}" priority &&
	test_must_fail flux update "${jobid}" queue=pdebug >queue-move.out 2>&1 &&
	grep -F "job size (2 core(s)) is greater than max resources limit" \
		queue-move.out &&
	grep -F "configured for queue (1 core(s))" queue-move.out &&
	flux job info "${jobid}" jobspec >queue-move.json &&
	jq -e ".attributes.system.queue == \"pbatch\"" <queue-move.json &&
	flux cancel "${jobid}" &&
	flux job wait-event -t 5 "${jobid}" clean
'

test_expect_success 'queue with the default core cap accepts a large core request' '
	flux jobtap query mf_priority.so >queue-limits.json &&
	jq -e ".queues.pbatch.max_sched_cores_per_assoc == 2147483647" \
		<queue-limits.json &&
	jobid=$(flux python "${SUBMIT_AS}" 50001 \
		--queue=pbatch -N1 -n64 sleep inf) &&
	flux job wait-event -t 5 "${jobid}" priority &&
	flux cancel "${jobid}" &&
	flux job wait-event -t 5 "${jobid}" clean
'

test_expect_success 'shut down flux-accounting service' '
	flux python -c "import flux; flux.Flux().rpc(\"accounting.shutdown_service\").get()"
'

test_done
