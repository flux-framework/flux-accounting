#!/bin/bash

test_description='test held jobs after bank updates, cancels, and plugin reloads'

. `dirname $0`/sharness.sh

mkdir -p config

MULTI_FACTOR_PRIORITY=${FLUX_BUILD_DIR}/src/plugins/.libs/mf_priority.so
CANCEL_ON_EVENT=${FLUX_BUILD_DIR}/t/.libs/cancel-on-event.so
HOLD_CLEANUP=${FLUX_BUILD_DIR}/t/.libs/hold-cleanup.so
SUBMIT_AS=${SHARNESS_TEST_SRCDIR}/scripts/submit_as.py
DB=$(pwd)/FluxAccountingTest.db

# jq filter for the held_jobs of the user's association in bank $bank
HELD='.mf_priority_map[] | select(.userid == 50001) |
	.banks[] | select(.bank_name == $bank) | .held_jobs'

mf_priority_quiescent() {
	flux jobtap query mf_priority.so >counters.json &&
	jq -e "[.. | objects | to_entries[] |
		select(.key | startswith(\"cur_\")) | .value | numbers] |
		all(. == 0)" counters.json &&
	jq -e "[.mf_priority_map[].banks[].held_jobs | length] |
		all(. == 0)" counters.json
}

export TEST_UNDER_FLUX_SCHED_SIMPLE_MODE="limited=1"
test_under_flux 4 job -o,--config-path=$(pwd)/config -Slog-stderr-level=1

test_expect_success 'allow guest access to testexec' '
	flux config load <<-EOF
	[exec.testexec]
	allow-guests = true
	EOF
'

test_expect_success 'create flux-accounting DB' '
	flux account -p ${DB} create-db
'

test_expect_success 'start flux-accounting service' '
	flux account-service -p ${DB} -t
'

test_expect_success 'add banks' '
	flux account add-bank root 1 &&
	flux account add-bank --parent-bank=root A 1 &&
	flux account add-bank --parent-bank=root B 1
'

test_expect_success 'add an association in each bank with a max-nodes limit' '
	flux account add-user \
		--username=user1 --userid=50001 --bank=A --max-nodes=1 &&
	flux account add-user \
		--username=user1 --userid=50001 --bank=B --max-nodes=1
'

test_expect_success 'load priority plugin' '
	flux jobtap load -r .priority-default \
		${MULTI_FACTOR_PRIORITY} "config=$(flux account export-json)" &&
	flux jobtap list | grep mf_priority
'

# Both associations are at their max-nodes limit, so a job held under bank A
# stays held when it is moved to bank B.
test_expect_success 'job1 runs under bank A' '
	job1=$(flux python ${SUBMIT_AS} 50001 -N1 sleep inf) &&
	flux job wait-event -t 5 ${job1} alloc
'

test_expect_success 'job3 runs under bank B' '
	job3=$(flux python ${SUBMIT_AS} 50001 --setattr=bank=B -N1 sleep inf) &&
	flux job wait-event -t 5 ${job3} alloc
'

test_expect_success 'job2 is held under bank A by the max-nodes limit' '
	job2=$(flux python ${SUBMIT_AS} 50001 -N1 sleep inf) &&
	flux job wait-event -t 5 \
		--match-context=description="max-resources-user-limit" \
		${job2} dependency-add
'

test_expect_success 'plugin tracks job2 as held under bank A' '
	job2_dec=$(flux job id -t dec ${job2}) &&
	flux jobtap query mf_priority.so > query.json &&
	test_debug "jq -S . <query.json" &&
	jq -e --arg bank A \
		"${HELD} | .[\"${job2_dec}\"].deps ==
		 [\"max-resources-user-limit\"]" <query.json &&
	jq -e --arg bank B "${HELD} | length == 0" <query.json
'

test_expect_success 'update bank of held job2 to bank B' '
	flux update ${job2} bank=B &&
	flux job wait-event -t 5 \
		--match-context=attributes.system.bank=B \
		${job2} jobspec-update
'

test_expect_success 'job2 is still held after moving to bank B' '
	test "$(flux jobs -no {state} ${job2})" = "DEPEND" &&
	test_must_fail flux job wait-event -t 1 ${job2} dependency-remove
'

test_expect_success 'plugin tracks job2 as held under bank B, not bank A' '
	flux jobtap query mf_priority.so > query.json &&
	test_debug "jq -S . <query.json" &&
	jq -e --arg bank A "${HELD} | length == 0" <query.json &&
	jq -e --arg bank B "${HELD} | length == 1" <query.json &&
	jq -e --arg bank B \
		"${HELD} | .[\"${job2_dec}\"].deps ==
		 [\"max-resources-user-limit\"]" <query.json
'

test_expect_success 'rejected duplicate load preserves plugin state' '
	flux jobtap query mf_priority.so >before-duplicate.json &&
	config=$(flux account export-json) &&
	test_must_fail flux jobtap load "${MULTI_FACTOR_PRIORITY}" \
		"config=${config}" &&
	flux jobtap query mf_priority.so >after-duplicate.json &&
	test_cmp before-duplicate.json after-duplicate.json
'

test_expect_success 'reload plugin while job2 is held' '
	flux jobtap remove mf_priority.so &&
	flux jobtap load ${MULTI_FACTOR_PRIORITY} \
		"config=$(flux account export-json)"
'

test_expect_success 'plugin still tracks job2 as held under bank B' '
	flux jobtap query mf_priority.so > query.json &&
	test_debug "jq -S . <query.json" &&
	jq -e --arg bank A "${HELD} | length == 0" <query.json &&
	jq -e --arg bank B "${HELD} | length == 1" <query.json &&
	jq -e --arg bank B \
		"${HELD} | .[\"${job2_dec}\"].deps ==
		 [\"max-resources-user-limit\"]" <query.json
'

test_expect_success 'cancel held job2' '
	flux cancel ${job2} &&
	flux job wait-event -t 5 ${job2} clean
'

test_expect_success 'plugin no longer tracks job2 as held' '
	flux jobtap query mf_priority.so > query.json &&
	test_debug "jq -S . <query.json" &&
	jq -e --arg bank A "${HELD} | length == 0" <query.json &&
	jq -e --arg bank B "${HELD} | length == 0" <query.json
'

# Bank B now has room, so a job held under bank A is released as soon as it is
# moved to bank B.
test_expect_success 'job4 is held under bank A by the max-nodes limit' '
	job4=$(flux python ${SUBMIT_AS} 50001 -N1 sleep inf) &&
	flux job wait-event -t 5 \
		--match-context=description="max-resources-user-limit" \
		${job4} dependency-add
'

test_expect_success 'cancel job3 so bank B is under its max-nodes limit' '
	flux cancel ${job3} &&
	flux job wait-event -t 5 ${job3} clean
'

test_expect_success 'job4 is still held under bank A' '
	job4_dec=$(flux job id -t dec ${job4}) &&
	flux jobtap query mf_priority.so > query.json &&
	test_debug "jq -S . <query.json" &&
	jq -e --arg bank A "${HELD} | has(\"${job4_dec}\")" <query.json
'

test_expect_success 'update bank of held job4 to bank B' '
	flux update ${job4} bank=B &&
	flux job wait-event -t 5 \
		--match-context=attributes.system.bank=B \
		${job4} jobspec-update
'

test_expect_success 'job4 is released under bank B' '
	flux job wait-event -t 5 \
		--match-context=description="max-resources-user-limit" \
		${job4} dependency-remove &&
	flux job wait-event -t 5 ${job4} alloc
'

test_expect_success 'plugin no longer tracks job4 as held' '
	flux jobtap query mf_priority.so > query.json &&
	test_debug "jq -S . <query.json" &&
	jq -e --arg bank A "${HELD} | length == 0" <query.json &&
	jq -e --arg bank B "${HELD} | length == 0" <query.json
'

test_expect_success 'clean up jobs' '
	flux cancel ${job1} ${job4} &&
	flux job wait-event -t 5 ${job1} clean &&
	flux job wait-event -t 5 ${job4} clean
'

test_expect_success 'plugin is in clean state after cleanup' '
	mf_priority_quiescent
'

# Hold two equal-priority jobs behind the last running job. Canceling the
# first candidate in DEPEND cannot start a nested sweep to release the second.
# With "cleanup" as the first argument, an epilog keeps the first candidate in
# CLEANUP until the second is allocated; otherwise it goes straight to
# INACTIVE.
check_release_after_cancel() {
	local mode=$1 blocker first second target job dep

	shift &&
	blocker=$(flux python "${SUBMIT_AS}" 50001 -N1 sleep inf) &&
	flux job wait-event -t 5 "${blocker}" alloc &&
	first=$(flux python "${SUBMIT_AS}" 50001 -N1 sleep inf) &&
	second=$(flux python "${SUBMIT_AS}" 50001 -N1 sleep inf) &&
	for job in "${first}" "${second}"; do
		for dep in "$@"; do
			flux job wait-event -t 5 --match-context=description="${dep}" \
				"${job}" dependency-add || return 1
		done
	done &&
	target=$(flux job id -t dec "${first}") &&
	flux jobtap load "${CANCEL_ON_EVENT}" topic=job.event.dependency-remove \
		id="${target}" &&
	if test "${mode}" = cleanup; then
		flux jobtap load "${HOLD_CLEANUP}" id="${target}"
	fi &&
	flux cancel "${blocker}" &&
	flux job wait-event -t 5 --match-context=type=cancel-on-event \
		"${first}" exception &&
	if test "${mode}" = cleanup; then
		flux job wait-event -t 5 "${first}" epilog-start
	else
		flux job wait-event -t 5 "${first}" clean
	fi &&
	flux job eventlog -f json "${first}" >first.json &&
	jq -es --arg dep "$1" \
		'[.[] | select(.name == "dependency-remove") | .context.description]
		 == [$dep]' first.json &&
	for dep in "$@"; do
		flux job wait-event -t 5 --match-context=description="${dep}" \
			"${second}" dependency-remove || return 1
	done &&
	flux job wait-event -t 5 "${second}" alloc &&
	if test "${mode}" = cleanup; then
		flux job eventlog -f json "${first}" >first.json &&
		jq -es 'all(.[]; .name != "clean")' first.json &&
		flux python -c "import flux; flux.Flux().rpc(
			\"job-manager.hold-cleanup.release\",
			{\"id\": ${target}}).get()" &&
		flux job wait-event -t 5 "${first}" clean &&
		flux jobtap remove hold-cleanup.so
	fi &&
	flux cancel "${second}" &&
	flux job wait-event -t 5 "${second}" clean &&
	mf_priority_quiescent &&
	flux jobtap remove cancel-on-event.so
}

# Run with FLUX_TEST_VALGRIND=1 to detect use of the freed job record
test_expect_success 'sweep continues after cancellation on the first of two removals' '
	flux account edit-user user1 --bank=A --max-running-jobs=1 &&
	flux account-priority-update -p ${DB} &&
	check_release_after_cancel inactive \
		max-running-jobs-user-limit max-resources-user-limit
'

test_expect_success 'sweep continues past a job held in CLEANUP after the first of two removals' '
	check_release_after_cancel cleanup \
		max-running-jobs-user-limit max-resources-user-limit
'

# raise only the running jobs limit while the blocker still uses the node
test_expect_success 'a canceled job with a remaining dependency is unheld in CLEANUP' '
	blocker=$(flux python "${SUBMIT_AS}" 50001 -N1 sleep inf) &&
	flux job wait-event -t 5 "${blocker}" alloc &&
	partial=$(flux python "${SUBMIT_AS}" 50001 -N1 sleep inf) &&
	for dep in max-running-jobs-user-limit max-resources-user-limit; do
		flux job wait-event -t 5 --match-context=description="${dep}" \
			"${partial}" dependency-add || return 1
	done &&
	target=$(flux job id -t dec "${partial}") &&
	flux jobtap load "${CANCEL_ON_EVENT}" topic=job.event.dependency-remove \
		id="${target}" &&
	flux jobtap load "${HOLD_CLEANUP}" id="${target}" &&
	flux account edit-user user1 --bank=A --max-running-jobs=2 &&
	flux account-priority-update -p ${DB} &&
	flux job wait-event -t 5 --match-context=type=cancel-on-event \
		"${partial}" exception &&
	flux job wait-event -t 5 "${partial}" epilog-start &&
	test "$(flux jobs -no {state} "${partial}")" = CLEANUP &&
	flux jobtap query mf_priority.so >query.json &&
	jq -e --arg bank A "${HELD} | length == 0" <query.json &&
	flux python -c "import flux; flux.Flux().rpc(
		\"job-manager.hold-cleanup.release\", {\"id\": ${target}}).get()" &&
	flux job wait-event -t 5 "${partial}" clean &&
	flux jobtap remove hold-cleanup.so &&
	flux jobtap remove cancel-on-event.so &&
	flux cancel "${blocker}" &&
	flux job wait-event -t 5 "${blocker}" clean &&
	mf_priority_quiescent
'

test_expect_success 'cancellation on the final removal leaves room for the next job' '
	flux account edit-user user1 --bank=A --max-running-jobs=1 --max-nodes=2 &&
	flux account-priority-update -p ${DB} &&
	check_release_after_cancel inactive max-running-jobs-user-limit
'

test_expect_success 'a job held in CLEANUP after its final removal leaves room for the next job' '
	check_release_after_cancel cleanup max-running-jobs-user-limit
'

# Move the first candidate to SCHED without updating the held list. The
# accounting removal will then fail when the blocker exits. Keep the failed
# candidate in CLEANUP so its INACTIVE callback cannot start another sweep.
test_expect_success 'sweep releases the next candidate after a live job fails release' '
	dep=max-running-jobs-user-limit &&
	blocker=$(flux python "${SUBMIT_AS}" 50001 -N1 sleep inf) &&
	flux job wait-event -t 5 "${blocker}" alloc &&
	flux queue stop &&
	first=$(flux python "${SUBMIT_AS}" 50001 -N1 sleep inf) &&
	second=$(flux python "${SUBMIT_AS}" 50001 -N1 sleep inf) &&
	for job in "${first}" "${second}"; do
		flux job wait-event -t 5 --match-context=description="${dep}" \
			"${job}" dependency-add || return 1
	done &&
	target=$(flux job id -t dec "${first}") &&
	flux jobtap load "${HOLD_CLEANUP}" id="${target}" &&
	flux python -c "import flux; flux.Flux().rpc(
		\"job-manager.hold-cleanup.remove-dependency\",
		{\"description\": \"${dep}\"}).get()" &&
	flux job wait-event -t 5 "${first}" priority &&
	flux cancel "${blocker}" &&
	flux job wait-event -t 5 --match-context=type=mf_priority \
		"${first}" exception &&
	flux job wait-event -t 5 "${first}" epilog-start &&
	flux job wait-event -t 5 --match-context=description="${dep}" \
		"${second}" dependency-remove &&
	test "$(flux jobs -no {state} "${first}")" = CLEANUP &&
	flux python -c "import flux; flux.Flux().rpc(
		\"job-manager.hold-cleanup.release\", {\"id\": ${target}}).get()" &&
	flux job wait-event -t 5 "${first}" clean &&
	flux jobtap remove hold-cleanup.so &&
	flux queue start &&
	flux job wait-event -t 5 "${second}" alloc &&
	flux cancel "${second}" &&
	flux job wait-event -t 5 "${second}" clean &&
	mf_priority_quiescent
'

test_expect_success 'job7 takes the only SCHED slot in bank A' '
	flux account edit-user user1 --bank=A --max-sched-jobs=1 &&
	flux account-priority-update -p ${DB} &&
	flux queue stop &&
	job7=$(flux python "${SUBMIT_AS}" 50001 -N1 sleep inf) &&
	flux job wait-event -t 5 "${job7}" priority
'

test_expect_success 'job8 and job9 are both held by the SCHED limit' '
	job8=$(flux python "${SUBMIT_AS}" 50001 -N1 sleep inf) &&
	job9=$(flux python "${SUBMIT_AS}" 50001 -N1 sleep inf) &&
	for job in "${job8}" "${job9}"; do
		flux job wait-event -t 5 \
			--match-context=description=max-sched-jobs-user-limit \
			"${job}" dependency-add || return 1
	done
'

# Canceling job7 frees the slot. Job8 frees it again when canceled in SCHED,
# starting a nested release pass. Job9 is released and canceled in that pass.
# Valgrind detects a stale reference when the first pass reaches job9.
test_expect_success 'a nested sweep can release and cancel a later candidate' '
	flux jobtap load "${CANCEL_ON_EVENT}" topic=job.state.sched &&
	flux cancel "${job7}" &&
	for job in "${job8}" "${job9}"; do
		flux job wait-event -t 5 \
			--match-context=description=max-sched-jobs-user-limit \
			"${job}" dependency-remove &&
		flux job wait-event -t 5 \
			--match-context=type=cancel-on-event \
			"${job}" exception &&
		flux job wait-event -t 5 "${job}" clean || return 1
	done &&
	mf_priority_quiescent &&
	flux jobtap remove cancel-on-event.so &&
	flux queue start
'

test_expect_success 'job11 waits on job10 with no accounting holds' '
	flux account edit-user user1 --bank=A --max-running-jobs=2 --max-nodes=2 &&
	flux account-priority-update -p ${DB} &&
	job10=$(flux python "${SUBMIT_AS}" 50001 -N1 sleep inf) &&
	flux job wait-event -t 5 "${job10}" alloc &&
	job11=$(flux python "${SUBMIT_AS}" 50001 -N1 \
		--dependency=afterany:"${job10}" sleep inf) &&
	flux job wait-event -t 5 \
		--match-context=description="after-finish=${job10}" \
		"${job11}" dependency-add &&
	flux jobtap query mf_priority.so >query.json &&
	jq -e --arg bank A "${HELD} | length == 0" <query.json
'

# The afterany dependency keeps job11 in DEPEND through reload. Adding a new
# accounting dependency during replay lets the subscriber cancel it inline.
test_expect_success 'job11 can become inactive while replay adds a hold' '
	flux account edit-user user1 --bank=A --max-running-jobs=1 &&
	flux jobtap load "${CANCEL_ON_EVENT}" topic=job.event.dependency-add &&
	flux jobtap remove mf_priority.so &&
	flux jobtap load "${MULTI_FACTOR_PRIORITY}" \
		"config=$(flux account export-json)" &&
	flux job wait-event -t 5 \
		--match-context=description=max-running-jobs-user-limit \
		"${job11}" dependency-add &&
	flux job wait-event -t 5 \
		--match-context=type=cancel-on-event "${job11}" exception &&
	flux job wait-event -t 5 "${job11}" clean &&
	flux jobtap query mf_priority.so >query.json &&
	jq -e --arg bank A "${HELD} | length == 0" <query.json
'

test_expect_success 'clean up the replay test' '
	flux jobtap remove cancel-on-event.so &&
	flux cancel "${job10}" &&
	flux job wait-event -t 5 "${job10}" clean &&
	mf_priority_quiescent
'

test_expect_success 'shut down flux-accounting service' '
	flux python -c "import flux; flux.Flux().rpc(\"accounting.shutdown_service\").get()"
'

test_done
