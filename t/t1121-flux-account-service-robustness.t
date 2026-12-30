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

test_expect_success 'a lone surrogate in format returns an error' '
	expect_error "view-bank:" \
		$RAW_RPC accounting.view_bank "{\"bank\":\"A\",\"format\":\"{\\ud800}\"}"
'

test_expect_success 'a lone surrogate in fields returns an error' '
	expect_error "invalid fields" \
		$RAW_RPC accounting.list_users "{\"fields\":[\"\\ud800\"]}"
'

test_expect_success 'a lone surrogate in a key returns an error' '
	expect_error "missing key in payload" \
		$RAW_RPC accounting.view_user "{\"\\ud800\":1}"
'

test_expect_success 'a huge field width in format is rejected' '
	expect_error "may not exceed 256" \
		flux account view-bank A -o "{bank:>3000000000}"
'

test_expect_success 'a huge precision in format is rejected' '
	expect_error "may not exceed 256" \
		flux account view-bank A -o "{job_usage:.3000000000f}"
'

test_expect_success 'a huge width in a format spec flux cannot parse is rejected' '
	expect_error "may not exceed 256" \
		flux account view-bank A -o "{job_usage:>3000000000.2_f}"
'

test_expect_success 'many wide fields in format are rejected' '
	fmt=$(printf "{bank:256}%.0s" 1 2 3 4 5) &&
	expect_error "may not add up to more than 1024" \
		flux account view-bank A -o "$fmt"
'

test_expect_success 'a very long format is rejected' '
	fmt=$(printf "{bank}%.0s" $(seq 200)) &&
	expect_error "format may not exceed 1024 characters" \
		flux account view-bank A -o "$fmt"
'

test_expect_success 'a nested replacement field in format is rejected' '
	expect_error "nested replacement fields are not allowed" \
		flux account view-bank A -o "{bank:>{bank_id}}"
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

test_expect_success 'a format that is not a string returns an error' '
	expect_error "format must be a string" \
		$RAW_RPC accounting.list_banks "{\"format\":[1]}"
'

test_expect_success 'shut down flux-accounting service' '
	flux python -c "import flux; flux.Flux().rpc(\"accounting.shutdown_service\").get()"
'

test_done
