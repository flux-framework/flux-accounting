#!/bin/bash

test_description='test that flux account jobs honors access.private-mode'

. `dirname $0`/sharness.sh

MULTI_FACTOR_PRIORITY=${FLUX_BUILD_DIR}/src/plugins/.libs/mf_priority.so
DB_PATH=$(pwd)/FluxAccountingTest.db

export TEST_UNDER_FLUX_NO_JOB_EXEC=y
export TEST_UNDER_FLUX_SCHED_SIMPLE_MODE="limited=1"
test_under_flux 1 job -Slog-stderr-level=1

# run a command as a guest user other than the instance owner
as_guest() {
	FLUX_HANDLE_ROLEMASK=0x2 FLUX_HANDLE_USERID=$(($(id -u)+1)) "$@"
}

# run a command as a user other than the instance owner with the admin role
as_admin() {
	FLUX_HANDLE_ROLEMASK=0xa FLUX_HANDLE_USERID=$(($(id -u)+1)) "$@"
}

test_expect_success 'create flux-accounting DB' '
	flux account -p ${DB_PATH} create-db
'

test_expect_success 'start flux-accounting service' '
	flux account-service -p ${DB_PATH} -t
'

test_expect_success 'load multi-factor priority plugin' '
	flux jobtap load -r .priority-default ${MULTI_FACTOR_PRIORITY}
'

test_expect_success 'add a bank and an association for the instance owner' '
	username=$(whoami) &&
	flux account add-bank root 1 &&
	flux account add-bank --parent-bank=root A 1 &&
	flux account add-user --username=${username} --userid=$(id -u) --bank=A &&
	flux account-priority-update -p ${DB_PATH}
'

test_expect_success 'submit a held job as the instance owner' '
	jobid=$(flux submit -S bank=A --urgency=hold hostname) &&
	flux job wait-event -vt 10 ${jobid} priority &&
	f58=$(flux job id -t f58 ${jobid})
'

# sees_job CMD...: run CMD and check that the owner's job is in its output
sees_job() {
	"$@" >jobs.out &&
	test_debug "cat jobs.out" &&
	grep ${f58} jobs.out
}

# misses_job CMD...: run CMD and check that the owner's job is not in its output
misses_job() {
	"$@" >jobs.out &&
	test_debug "cat jobs.out" &&
	test_must_fail grep ${f58} jobs.out
}

test_expect_success 'a guest can list the owner'"'"'s jobs by default' '
	sees_job as_guest flux account jobs ${username}
'

test_expect_success 'enable access.private-mode' '
	flux config load <<-EOT
	[access]
	private-mode = true
	EOT
'

test_expect_success 'a guest cannot list the owner'"'"'s jobs in private mode' '
	misses_job as_guest flux account jobs ${username}
'

test_expect_success 'a guest cannot look up the owner'"'"'s job by ID in private mode' '
	misses_job as_guest flux account jobs ${username} -j ${jobid}
'

test_expect_success 'a guest cannot see the owner'"'"'s job priority breakdown in private mode' '
	misses_job as_guest flux account jobs ${username} -v -j ${jobid}
'

test_expect_success 'a user with the admin role can list the owner'"'"'s jobs in private mode' '
	sees_job as_admin flux account jobs ${username}
'

test_expect_success 'the instance owner can list their jobs in private mode' '
	sees_job flux account jobs ${username}
'

test_expect_success 'cancel the job' '
	flux cancel ${jobid}
'

test_expect_success 'shut down flux-accounting service' '
	flux python -c "import flux; flux.Flux().rpc(\"accounting.shutdown_service\").get()"
'

test_done
