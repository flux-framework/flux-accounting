#!/bin/bash

test_description='test that a malformed request cannot stop flux-accounting service'

. `dirname $0`/sharness.sh

DB_PATH=$(pwd)/FluxAccountingTest.db
RAW_RPC="flux python ${SHARNESS_TEST_SRCDIR}/scripts/raw_rpc.py"

export TEST_UNDER_FLUX_NO_JOB_EXEC=y
export TEST_UNDER_FLUX_SCHED_SIMPLE_MODE="limited=1"
test_under_flux 1 job -Slog-stderr-level=1

# run a command as a guest user, with a timeout in case the service is gone.
# Use a subshell: in POSIX mode, bash 4 keeps "VAR=x func" assignments
# after func returns.
as_guest() {
	(
		export FLUX_HANDLE_ROLEMASK=0x2 &&
		export FLUX_HANDLE_USERID=$(($(id -u)+1)) &&
		run_timeout 30 "$@"
	)
}

# expect_error PATTERN CMD...
# Run CMD as a guest, expect it to fail with an error matching PATTERN,
# and check that the service is still running and responding.
expect_error() {
	local pattern="$1" &&
	shift &&
	test_must_fail as_guest "$@" >error.out 2>&1 &&
	test_debug "cat error.out" &&
	grep "$pattern" error.out &&
	run_timeout 30 flux account list-banks >/dev/null
}

test_expect_success 'create flux-accounting DB' '
	flux account -p ${DB_PATH} create-db
'

test_expect_success 'start flux-accounting service' '
	flux account-service -p ${DB_PATH} -t
'

test_expect_success 'add a bank and a user' '
	flux account add-bank root 1 &&
	flux account add-bank --parent-bank=root A 1 &&
	flux account add-user --username=user1 --bank=A
'

test_expect_success 'a lone surrogate in fields returns an error' '
	expect_error "invalid fields" \
		$RAW_RPC accounting.list_users "{\"fields\":[\"\\ud800\"]}"
'

test_expect_success 'a lone surrogate in a key returns an error' '
	expect_error "missing key in payload" \
		$RAW_RPC accounting.view_user "{\"\\ud800\":1}"
'

test_expect_success 'a reasonable field width in format still works' '
	as_guest flux account view-bank A -o "{bank:>20}" >width.out &&
	grep "^ \{19\}A$" width.out
'

test_expect_success 'a payload that is not JSON returns an error' '
	expect_error "payload is not valid JSON" \
		$RAW_RPC accounting.list_banks "{not json"
'

test_expect_success 'a payload that is not a JSON object returns an error' '
	expect_error "payload must be a JSON object" \
		$RAW_RPC accounting.list_banks "[1,2,3]"
'

test_expect_success 'a format with a huge width is ignored by the service' '
	as_guest $RAW_RPC accounting.list_banks \
		"{\"format\":\"{bank:>3000000000}\"}" >huge_format.out &&
	test_debug "cat huge_format.out" &&
	grep "rows" huge_format.out &&
	run_timeout 30 flux account list-banks >/dev/null
'

test_expect_success 'shut down flux-accounting service' '
	flux python -c "import flux; flux.Flux().rpc(\"accounting.shutdown_service\").get()"
'

test_done
