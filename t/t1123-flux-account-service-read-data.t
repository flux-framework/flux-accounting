#!/bin/bash

test_description='test that flux-accounting service read methods return data'

. `dirname $0`/sharness.sh

DB_PATH=$(pwd)/FluxAccountingTest.db
RAW_RPC="flux python ${SHARNESS_TEST_SRCDIR}/scripts/raw_rpc.py"

export TEST_UNDER_FLUX_NO_JOB_EXEC=y
export TEST_UNDER_FLUX_SCHED_SIMPLE_MODE="limited=1"
test_under_flux 1 job -Slog-stderr-level=1

# run a command as a guest user. Use a subshell: in POSIX mode, bash 4 keeps
# "VAR=x func" assignments after func returns.
as_guest() {
	(
		export FLUX_HANDLE_ROLEMASK=0x2 &&
		export FLUX_HANDLE_USERID=$(($(id -u)+1)) &&
		"$@"
	)
}

# guest_rpc TOPIC PAYLOAD
# Send PAYLOAD to TOPIC as a guest and print the response as JSON.
guest_rpc() {
	as_guest flux python -c "
import flux, json, sys
print(json.dumps(flux.Flux().rpc(sys.argv[1], sys.argv[2]).get()))
" "$@"
}

test_expect_success 'create flux-accounting DB' '
	flux account -p ${DB_PATH} create-db
'

test_expect_success 'start flux-accounting service' '
	flux account-service -p ${DB_PATH} -t
'

test_expect_success 'add banks and a user' '
	flux account add-bank root 1 &&
	flux account add-bank --parent-bank=root A 1 &&
	flux account add-user --username=user1 --bank=A
'

test_expect_success 'list_users returns columns and rows' '
	guest_rpc accounting.list_users "{\"fields\":[\"username\",\"bank\"]}" \
		>list_users.json &&
	jq -e ".list_users == {columns: [\"username\",\"bank\"], rows: [[\"user1\",\"A\"]]}" \
		list_users.json
'

test_expect_success 'view_user returns rows and the list of banks' '
	guest_rpc accounting.view_user \
		"{\"username\":\"user1\",\"fields\":[\"bank\"],\"list_banks\":true}" \
		>view_user.json &&
	jq -e ".view_user == {columns: [\"bank\"], rows: [[\"A\"]], banks: [\"A\"]}" \
		view_user.json
'

test_expect_success 'list_banks returns columns and rows' '
	guest_rpc accounting.list_banks "{\"fields\":[\"bank\"]}" >list_banks.json &&
	jq -e ".list_banks == {columns: [\"bank\"], rows: [[\"root\"],[\"A\"]]}" \
		list_banks.json
'

test_expect_success 'list_projects and view_project return columns and rows' '
	guest_rpc accounting.list_projects "{\"fields\":[\"project\"]}" \
		>list_projects.json &&
	jq -e ".list_projects == {columns: [\"project\"], rows: [[\"*\"]]}" \
		list_projects.json &&
	guest_rpc accounting.view_project "{\"project\":\"*\"}" >view_project.json &&
	jq -e ".view_project.rows[0][1] == \"*\"" view_project.json
'

test_expect_success 'list_factors and view_factor return columns and rows' '
	guest_rpc accounting.list_factors "{\"fields\":[\"factor\"]}" \
		>list_factors.json &&
	jq -e ".list_factors.rows | length == 4" list_factors.json &&
	guest_rpc accounting.view_factor "{\"factor\":\"fairshare\"}" \
		>view_factor.json &&
	jq -e ".view_factor == {columns: [\"factor\",\"weight\"], rows: [[\"fairshare\",100000]]}" \
		view_factor.json
'

test_expect_success 'list_configs and view_config return columns and rows' '
	guest_rpc accounting.list_configs "{\"fields\":[\"key\"]}" \
		>list_configs.json &&
	jq -e ".list_configs.columns == [\"key\"]" list_configs.json &&
	guest_rpc accounting.view_config "{\"key\":\"decay_method\"}" \
		>view_config.json &&
	jq -e ".view_config == {columns: [\"key\",\"value\"], rows: [[\"decay_method\",\"periodic\"]]}" \
		view_config.json
'

test_expect_success 'an empty list_queues returns no rows' '
	guest_rpc accounting.list_queues "{\"fields\":[\"queue\",\"priority\"]}" \
		>list_queues.json &&
	jq -e ".list_queues == {columns: [\"queue\",\"priority\"], rows: []}" \
		list_queues.json
'

test_expect_success 'a format key in a request is ignored' '
	guest_rpc accounting.list_banks \
		"{\"fields\":[\"bank\"],\"format\":\"{bank:>20}\"}" \
		>format_ignored.json &&
	jq -e ".list_banks.rows == [[\"root\"],[\"A\"]]" format_ignored.json
'

test_expect_success 'fields as a string returns an error' '
	test_must_fail as_guest $RAW_RPC accounting.list_users \
		"{\"fields\":\"username\"}" >fields_string.out &&
	grep "list-users: ValueError: fields must be a list of strings" \
		fields_string.out
'

test_expect_success 'view-user of a missing user still returns an error' '
	test_must_fail as_guest flux account view-user foo >no_user.out 2>&1 &&
	grep "view-user: ValueError: user foo not found in association_table" \
		no_user.out
'

test_expect_success 'list-queues with no queues prints only the header' '
	cat <<-EOF >list_queues.expected &&
	queue | priority
	------+---------

	EOF
	as_guest flux account list-queues --fields=queue,priority \
		>list_queues.out &&
	test_cmp list_queues.expected list_queues.out
'

test_expect_success 'list-queues --json with no queues prints an empty list' '
	as_guest flux account list-queues --json >list_queues_json.out &&
	echo "[]" >list_queues_json.expected &&
	test_cmp list_queues_json.expected list_queues_json.out
'

test_expect_success 'list_queues and view_queue return columns and rows' '
	flux account add-queue bronze --priority=5 &&
	guest_rpc accounting.list_queues "{\"fields\":[\"queue\",\"priority\"]}" \
		>list_queues_bronze.json &&
	jq -e ".list_queues == {columns: [\"queue\",\"priority\"], rows: [[\"bronze\",5]]}" \
		list_queues_bronze.json &&
	guest_rpc accounting.view_queue "{\"queue\":\"bronze\"}" >view_queue.json &&
	jq -e ".view_queue.columns[0:2] == [\"queue\",\"priority\"]" view_queue.json &&
	jq -e ".view_queue.rows | length == 1" view_queue.json &&
	jq -e ".view_queue.rows[0][0:2] == [\"bronze\",5]" view_queue.json
'

test_expect_success 'view-user -o with --list-banks formats association rows' '
	cat <<-EOF >list_banks_format.expected &&
	username
	user1
	EOF
	as_guest flux account view-user user1 --list-banks -o "{username}" \
		>list_banks_format.out &&
	test_cmp list_banks_format.expected list_banks_format.out
'

test_expect_success 'an empty --fields lists every column' '
	as_guest flux account list-banks >all_fields.expected &&
	as_guest flux account list-banks --fields "" >all_fields.out &&
	test_cmp all_fields.expected all_fields.out
'

test_expect_success 'a bad column in -o keeps the error shape of the service' '
	test_must_fail as_guest flux account list-users -o "{foo}" \
		>bad_column.out 2>&1 &&
	grep "list-users: ValueError: Invalid column name in format string: foo" \
		bad_column.out
'

test_expect_success 'view_bank returns the bank, its tree, and its users' '
	guest_rpc accounting.view_bank \
		"{\"bank\":\"A\",\"tree\":true,\"users\":true}" >view_bank.json &&
	jq -e ".view_bank.rows[0][1] == \"A\"" view_bank.json &&
	jq -e ".view_bank.tree == [{type: \"user\", depth: 0, bank: \"A\",
		username: \"user1\", shares: 1, job_usage: 0.0, fairshare: 0.5,
		active: 1}]" view_bank.json &&
	jq -e ".view_bank.users.rows[0][0] == \"user1\"" view_bank.json
'

test_expect_success 'view-bank -P without -t returns an error' '
	test_must_fail as_guest flux account view-bank A -P >parsable.out 2>&1 &&
	grep "view-bank: ValueError: -P/--parsable can only be passed with -t/--tree" \
		parsable.out
'

test_expect_success 'bank_info returns sharetree nodes in display order' '
	guest_rpc accounting.bank_info "{\"tree\":\"root\"}" >bank_info.json &&
	jq -e ".bank_info.default_bank == null" bank_info.json &&
	jq -e "[.bank_info.nodes[].shortname] == [\"root\",\"A\",\"user1\"]" \
		bank_info.json &&
	jq -e ".bank_info.nodes[0] == {shortname: \"root\", depth: 0,
		isuser: false, shares: 1, nshares: 1, usage: 0, nusage: 1,
		fshare: \"inf\"}" bank_info.json &&
	jq -e ".bank_info.nodes[1].fshare == \"nan\"" bank_info.json
'

test_expect_success 'bank_info without a user or bank returns an error' '
	test_must_fail as_guest $RAW_RPC accounting.bank_info "{}" \
		>bank_info_no_target.out 2>&1 &&
	grep "bank-info: ValueError: one of user, tree, tree_no_users, to_root is required" \
		bank_info_no_target.out
'

test_expect_success 'show_usage returns columns and rows' '
	guest_rpc accounting.show_usage "{\"table\":\"associations\",\"limit\":10}" \
		>show_usage_assoc.json &&
	jq -e ".show_usage == {columns: [\"username\",\"bank\",\"job_usage\"],
		rows: [[\"user1\",\"A\",0.0]]}" show_usage_assoc.json &&
	guest_rpc accounting.show_usage "{\"table\":\"banks\",\"limit\":10}" \
		>show_usage_banks.json &&
	jq -e ".show_usage == {columns: [\"bank\",\"job_usage\"],
		rows: [[\"A\",0.0]]}" show_usage_banks.json
'

test_expect_success 'run a job and fetch its job record' '
	jobid=$(flux submit --wait-event=alloc hostname) &&
	flux cancel ${jobid} &&
	flux job wait-event ${jobid} clean &&
	flux account-fetch-job-records -p ${DB_PATH}
'

test_expect_success 'view_job_records returns a list of job records' '
	guest_rpc accounting.view_job_records "{}" >view_job_records.json &&
	jq -e ".view_job_records.jobs | length == 1" view_job_records.json &&
	jq -e ".view_job_records.jobs[0] | keys == [
		\"actual_duration\",\"bank\",\"jobid\",\"ncores\",
		\"ngpus\",\"nnodes\",\"project\",\"requested_duration\",
		\"t_inactive\",\"t_run\",\"t_submit\",\"userid\",\"username\"]" \
		view_job_records.json &&
	jq -e ".view_job_records.jobs[0].jobid == $(flux job id --to=dec ${jobid})" \
		view_job_records.json
'

test_expect_success 'view_job_records only returns R if asked to' '
	guest_rpc accounting.view_job_records "{\"include_resources\":true}" \
		>view_job_records_r.json &&
	jq -e ".view_job_records.jobs[0].resources | fromjson | .version == 1" \
		view_job_records_r.json
'

test_expect_success 'view_usage_report returns usage per job size bin' '
	guest_rpc accounting.view_usage_report \
		"{\"start\":\"1\",\"end\":\"4102444800\",\"job_size_bins\":\"0,2\"}" \
		>view_usage_report.json &&
	jq -e ".view_usage_report | keys ==
		[\"report_type\",\"rows\",\"sizebins\",\"time_unit\",\"total\"]" \
		view_usage_report.json &&
	jq -e ".view_usage_report.sizebins == [0,2]" view_usage_report.json &&
	jq -e ".view_usage_report.total | length == 2" view_usage_report.json
'

test_expect_success 'view-job-records prints the default table' '
	as_guest flux account view-job-records >job_records.out &&
	grep ${jobid} job_records.out
'

test_expect_success 'view-job-records -o formats job records' '
	cat <<-EOF >job_records_format.expected &&
	jobid.dec
	$(flux job id --to=dec ${jobid})

	EOF
	as_guest flux account view-job-records -o "{jobid.dec}" \
		>job_records_format.out &&
	test_cmp job_records_format.expected job_records_format.out
'

test_expect_success 'view-job-records -o {resources} fetches R' '
	as_guest flux account view-job-records -o "{resources}" \
		>job_records_r.out &&
	grep R_lite job_records_r.out
'

test_expect_success 'shut down flux-accounting service' '
	flux python -c "import flux; flux.Flux().rpc(\"accounting.shutdown_service\").get()"
'

test_done
