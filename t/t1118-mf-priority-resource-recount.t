#!/bin/bash

test_description='charge resources changed by a later job.new callback'

. `dirname $0`/sharness.sh

MULTI_FACTOR_PRIORITY=${FLUX_BUILD_DIR}/src/plugins/.libs/mf_priority.so
EXPAND_JOB_RESOURCES=${FLUX_BUILD_DIR}/t/.libs/expand-job-resources.so
SUBMIT_AS=${SHARNESS_TEST_SRCDIR}/scripts/submit_as.py
DB=$(pwd)/FluxAccountingTest.db
BANK_A='.mf_priority_map[] | select(.userid == 50001) |
	.banks[] | select(.bank_name == "A")'

export TEST_UNDER_FLUX_SCHED_SIMPLE_MODE="limited=1"
test_under_flux 4 job -Slog-stderr-level=1

test_expect_success 'allow guest access to testexec' '
	flux config load <<-EOF
	[exec.testexec]
	allow-guests = true
	EOF
'

test_expect_success 'configure a two-node association limit' '
	flux account -p "${DB}" create-db &&
	flux account-service -p "${DB}" -t &&
	flux account add-bank root 1 &&
	flux account add-bank --parent-bank=root A 1 &&
	flux account add-user --username=user1 --userid=50001 --bank=A --max-nodes=2 &&
	flux jobtap load -r .priority-default "${MULTI_FACTOR_PRIORITY}" \
		"config=$(flux account export-json)"
'

test_expect_success 'one node is in use when the next job is resized' '
	job1=$(flux python "${SUBMIT_AS}" 50001 -N1 sleep inf) &&
	flux job wait-event -t 5 "${job1}" alloc &&
	flux jobtap load "${EXPAND_JOB_RESOURCES}"
'

test_expect_success 'accounting holds a job whose updated request cannot fit' '
	job2=$(flux python "${SUBMIT_AS}" 50001 -N1 sleep inf) &&
	flux job wait-event -t 5 \
		--match-context=description=max-resources-user-limit \
		"${job2}" dependency-add &&
	job2_dec=$(flux job id -t dec "${job2}") &&
	flux jobtap query mf_priority.so >query.json &&
	jq -e --arg job "${job2_dec}" \
		"${BANK_A} | .held_jobs[\$job] | .nnodes == 2 and
		 .deps == [\"max-resources-user-limit\"]" <query.json
'

test_expect_success 'accounting releases the resized job when both nodes fit' '
	flux cancel "${job1}" &&
	flux job wait-event -t 5 \
		--match-context=description=max-resources-user-limit \
		"${job2}" dependency-remove &&
	flux job wait-event -t 5 "${job2}" alloc &&
	flux cancel "${job2}" &&
	flux job wait-event -t 5 "${job2}" clean
'

test_expect_success 'a resized job that fits charges two SCHED nodes' '
	flux queue stop &&
	job3=$(flux python "${SUBMIT_AS}" 50001 -N1 sleep inf) &&
	flux job wait-event -t 5 "${job3}" priority &&
	flux jobtap query mf_priority.so >query.json &&
	jq -e "${BANK_A} | .cur_sched_jobs == 1 and
		.queue_usage[\"\"].cur_sched_nodes == 2 and
		(.held_jobs | length == 0)" <query.json
'

test_expect_success 'canceling the resized job returns both SCHED nodes' '
	flux cancel "${job3}" &&
	flux job wait-event -t 5 "${job3}" clean &&
	flux jobtap query mf_priority.so >query.json &&
	jq -e "${BANK_A} | .cur_sched_jobs == 0 and
		.queue_usage[\"\"].cur_sched_nodes == 0" <query.json &&
	flux jobtap remove expand-job-resources.so &&
	flux queue start
'

test_expect_success 'shut down flux-accounting service' '
	flux python -c "import flux; flux.Flux().rpc(\"accounting.shutdown_service\").get()"
'

test_done
