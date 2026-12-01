#!/bin/bash

test_description='Test flux account-update-db command'
. `dirname $0`/sharness.sh

DB_PATHv1=$(pwd)/FluxAccountingTestv1.db
DB_PATHv2=$(pwd)/FluxAccountingTestv2.db
MODIFY_DB=${SHARNESS_TEST_SRCDIR}/scripts/modify_accounting_db.py
CHECK_TABLES=${SHARNESS_TEST_SRCDIR}/scripts/check_db_info.py
DB_INTEGRITY_CHECK=${SHARNESS_TEST_SRCDIR}/scripts/db_integrity_check.py
OLD_DB=$(pwd)/oldFluxAccounting.db
MULTI_FACTOR_PRIORITY=${FLUX_BUILD_DIR}/src/plugins/.libs/mf_priority.so
QUERYCMD="flux python ${SHARNESS_TEST_SRCDIR}/scripts/query.py"
REPAIR="flux python ${SHARNESS_TEST_SRCDIR}/scripts/assoc_usage_repair.py"

export TEST_UNDER_FLUX_NO_JOB_EXEC=y
export TEST_UNDER_FLUX_SCHED_SIMPLE_MODE="limited=1"
test_under_flux 1 job -Slog-stderr-level=1

# check that a query against a DB returns the expected value
# arg1 - database path
# arg2 - query that selects a single value
# arg3 - expected value
check_db_value() {
	local dbpath=$1
	local query=$2
	local expected=$3
	local actual

	actual=$(${QUERYCMD} -t 100 ${dbpath} "${query}" | awk -F' = ' '{print $2}')
	if test "${actual}" != "${expected}"; then
		echo "expected '${expected}' but got '${actual}' for: ${query}" >&2
		return 1
	fi
}

test_expect_success 'create a flux-accounting DB' '
	flux account -p $(pwd)/FluxAccountingTestv1.db create-db
'

test_expect_success 'start flux-accounting service' '
	flux account-service -p ${DB_PATHv1} -t
'

test_expect_success 'add some banks to the DB' '
	flux account add-bank root 1 &&
	flux account add-bank --parent-bank=root A 1 &&
	flux account add-bank --parent-bank=root B 1 &&
	flux account add-bank --parent-bank=root C 1 &&
	flux account add-bank --parent-bank=root D 1 &&
	flux account add-bank --parent-bank=D E 1 &&
	flux account add-bank --parent-bank=D F 1
'

test_expect_success 'add some users to the DB' '
	flux account add-user --username=user5011 --userid=5011 --bank=A &&
	flux account add-user --username=user5012 --userid=5012 --bank=A &&
	flux account add-user --username=user5013 --userid=5013 --bank=B &&
	flux account add-user --username=user5014 --userid=5014 --bank=C
'

test_expect_success 'insert some rows into the jobs table' '
	flux python -c "
import sqlite3
conn = sqlite3.connect(\"${DB_PATHv1}\")
conn.executemany(
    \"INSERT INTO jobs (id, userid, t_submit, t_run, t_inactive, ranks, R, jobspec) \"
    \"VALUES (?, ?, ?, ?, ?, ?, ?, ?)\",
    [(str(i), 5011, 0.0, 0.0, 0.0, \"0\", \"{}\", \"{}\") for i in range(100)],
)
conn.commit()
conn.close()
"
'

test_expect_success 'create a new flux-accounting DB with an additional table, additional columns in existing tables, and a removed column' '
	flux python ${MODIFY_DB} ${DB_PATHv2}
'

test_expect_success 'run flux account-update-db' '
	flux account-update-db -p ${DB_PATHv1} --new-db ${DB_PATHv2}
'

test_expect_success 'jobs rows survived and new column was added in place' '
	flux python -c "
import sqlite3
conn = sqlite3.connect(\"${DB_PATHv1}\")
cur = conn.cursor()
assert cur.execute(\"SELECT COUNT(*) FROM jobs\").fetchone()[0] == 100
cols = [c[1] for c in cur.execute(\"PRAGMA table_info(jobs)\").fetchall()]
assert \"queue\" in cols, cols
conn.close()
"
'

test_expect_success 'get all the tables of the old DB and check that new table was added' '
	flux python ${CHECK_TABLES} -p ${DB_PATHv1} -t | sort > tables.test &&
	cat <<-EOF | sort >tables.expected
	sqlite_sequence
	association_table
	bank_table
	job_usage_factor_table
	t_half_life_period_table
	usage_decay_state
	project_table
	project_usage_state
	jobs
	priority_factor_weight_table
	config_table
	job_usage_per_association_table
	organization
	queue_table
	EOF
	test_cmp tables.expected tables.test
'

test_expect_success 'get all the columns of the updated table in the DB and check that new columns were added' '
	flux python ${CHECK_TABLES} -p ${DB_PATHv1} -c association_table | sort > association_table_columns.test &&
	cat <<-EOF | sort > association_table_columns.expected
	table name: association_table
	creation_time
	mod_time
	active
	username
	userid
	bank
	default_bank
	shares
	job_usage
	fairshare
	max_running_jobs
	max_active_jobs
	max_nodes
	max_cores
	queues
	projects
	default_project
	max_sched_jobs
	organization
	yrs_experience
	EOF
	test_cmp association_table_columns.expected association_table_columns.test
'

test_expect_success 'get all the columns from the queue_table and make sure the dropped column does not show up' '
	flux python ${CHECK_TABLES} -p ${DB_PATHv1} -c queue_table | sort > queue_table_columns.test &&
	cat <<-EOF | sort > queue_table_columns.expected
	table name: queue_table
	queue
	priority
	EOF
	test_cmp queue_table_columns.expected queue_table_columns.test
'

test_expect_success 'shut down flux-accounting service' '
	flux python -c "import flux; flux.Flux().rpc(\"accounting.shutdown_service\").get()"
'

# test updating flux-accounting databases from older versions,
# starting with v0.10.0
for db in ${SHARNESS_TEST_SRCDIR}/expected/test_dbs/*; do
	if [[ $db == *FluxAccounting* ]]; then
		tmp_db=$(basename $db | cut -d '.' -f 1)_tmp.db
		cp $db $tmp_db
		chmod +rw $tmp_db
		test_expect_success 'update old DB: '$(basename $db) \
			"flux account-update-db -v -p $tmp_db > update.test 2>&1"
		test_expect_success 'verify backup was created: '$(basename $db) \
			"test -f ${tmp_db}.backup"
		test_expect_success 'verify INFO logs appear: '$(basename $db) \
			"grep -E '(checking for new tables|\
checking for new columns|\
migration complete|\
updated database schema version to)' update.test"
		test_expect_success 'start flux-accounting service' \
			"flux account-service -p $tmp_db -t"
		test_expect_success 'add a bank: '$(basename $db) \
			"flux account add-bank --parent-bank=root G 1"
		test_expect_success 'add a user: '$(basename $db) \
			"flux account add-user --username=fluxuser --bank=G"
		test_expect_success 'check validity of DB: '$(basename $db) \
			"flux python ${DB_INTEGRITY_CHECK} $tmp_db > result.out && grep 'ok' result.out"
		test_expect_success 'make sure decay method set to "periodic": '$(basename $db) \
			"flux account view-config decay_method > decay_method.out && grep \"periodic\" decay_method.out"
		test_expect_success 'usage_decay_state starts with no rows: '$(basename $db) \
			"check_db_value $tmp_db \"SELECT COUNT(*) AS n FROM usage_decay_state;\" 0"
		test_expect_success 'setting decay_method=continuous initializes usage_decay_state: '$(basename $db) \
			"flux account edit-config decay_method=continuous &&
			 check_db_value $tmp_db \"SELECT COUNT(*) AS n FROM usage_decay_state WHERE cluster='cluster' AND last_update > 0;\" 1"
		test_expect_success 'shutdown flux-accounting service' \
			"flux python -c 'import flux; flux.Flux().rpc(\"accounting.shutdown_service\").get()'"
	fi
done

test_expect_success 'create a DB with an older schema version' '
	cat <<-EOF >create_old_db.py
	import sqlite3
	from fluxacct.database import create as c

	old_db = "oldFluxAccounting.db"
	c.create_db(old_db)

	conn = sqlite3.connect(old_db)
	cur = conn.cursor()

	# update user_version for DB
	cur.execute("PRAGMA user_version = 1")
	conn.commit()
	EOF
	flux python create_old_db.py
'

test_expect_success 'load multi-factor priority plugin' '
	flux jobtap load -r .priority-default ${MULTI_FACTOR_PRIORITY}
'

test_expect_success 'check that mf_priority plugin is loaded' '
	flux jobtap list | grep mf_priority
'

test_expect_success 'trying to load flux-accounting service with an old DB should fail' '
	test_must_fail flux account-service -p ${OLD_DB} > out_of_date.out 2>&1 &&
	grep "flux-accounting database out of date" out_of_date.out
'

test_expect_success 'try to send information to plugin when old DB has not been updated (will upgrade DB)' '
	flux account-priority-update -p ${OLD_DB}
'

test_expect_success 'start flux-accounting service after updating DB' '
	flux account-service -p ${OLD_DB} -t
'

test_expect_success 'successfully call a flux account command after the old DB has been updated' '
	flux account add-bank root 1
'

test_expect_success 'call update-db from the / directory to make sure command works' '
	(cd / && flux account-update-db -p ${OLD_DB})
'

test_expect_success 'update a v0.10.0 DB that does not have a queue_table' '
	cp ${SHARNESS_TEST_SRCDIR}/expected/test_dbs/FluxAccountingv0-10-0.db v0_10.db &&
	chmod +rw v0_10.db &&
	flux account-update-db -p v0_10.db
'

test_expect_success 'queue_table created during update replaces NULL with defaults' '
	cat <<-EOF >check_new_queue_table.py &&
	import sqlite3

	conn = sqlite3.connect("v0_10.db")
	# edit-queue <queue> --<limit> -1 writes NULL; ON CONFLICT REPLACE must
	# turn it into the column default instead of failing NOT NULL
	conn.execute("INSERT INTO queue_table (queue, priority) VALUES (?, NULL)", ("gold",))
	conn.execute("UPDATE queue_table SET max_running_jobs = NULL WHERE queue = ?", ("gold",))
	row = conn.execute(
	    "SELECT priority, max_running_jobs FROM queue_table WHERE queue = ?", ("gold",)
	).fetchone()
	assert row == (0, 100), row
	EOF
	flux python check_new_queue_table.py
'

test_expect_success 'seed a v0.61.0 DB with a queue that sets every column' '
	cp ${SHARNESS_TEST_SRCDIR}/expected/test_dbs/FluxAccountingv0-61-0.db seeded.db &&
	chmod +rw seeded.db &&
	cat <<-EOF >seed_queue.py &&
	import json
	import sqlite3

	conn = sqlite3.connect("seeded.db")
	cols = [c[1] for c in conn.execute("PRAGMA table_info(queue_table)")]
	vals = ["gold"] + [i + 7 for i in range(len(cols) - 1)]
	placeholders = ", ".join(["?"] * len(cols))
	conn.execute(
	    "INSERT INTO queue_table (" + ", ".join(cols) + ") VALUES (" + placeholders + ")",
	    vals,
	)
	conn.commit()
	with open("seeded_queue.json", "w") as fp:
	    json.dump(dict(zip(cols, vals)), fp)
	EOF
	flux python seed_queue.py
'

test_expect_success 'update the seeded DB' '
	flux account-update-db -p seeded.db
'

test_expect_success 'retained queue values survive, removed columns are gone' '
	cat <<-EOF >check_queue.py &&
	import json
	import sqlite3

	with open("seeded_queue.json") as fp:
	    expected = json.load(fp)
	conn = sqlite3.connect("seeded.db")
	conn.row_factory = sqlite3.Row
	row = dict(
	    conn.execute("SELECT * FROM queue_table WHERE queue = ?", ("gold",)).fetchone()
	)
	removed = {
	    "min_nodes_per_job",
	    "max_nodes_per_job",
	    "max_time_per_job",
	    "max_nodes_per_assoc",
	}
	assert not removed & row.keys(), row.keys()
	for col, val in row.items():
	    assert val == expected[col], (col, val, expected[col])
	# the rebuilt queue_table must keep ON CONFLICT REPLACE from the template
	conn.execute("UPDATE queue_table SET max_running_jobs = NULL WHERE queue = ?", ("gold",))
	assert conn.execute("SELECT max_running_jobs FROM queue_table").fetchone()[0] == 100
	EOF
	flux python check_queue.py
'

test_expect_success 'create a template DB whose queue_table rejects existing rows' '
	cp ${SHARNESS_TEST_SRCDIR}/expected/test_dbs/FluxAccountingv0-40-0.db rollback.db &&
	chmod +rw rollback.db &&
	cat <<-EOF >bad_template.py &&
	import sqlite3
	from fluxacct.database import create as c

	c.create_db("bad_template.db")
	conn = sqlite3.connect("bad_template.db")
	sql = conn.execute(
	    "SELECT sql FROM sqlite_master WHERE name = ?", ("queue_table",)
	).fetchone()[0]
	conn.execute("DROP TABLE queue_table")
	conn.execute(sql.replace("PRIMARY KEY", "CHECK (priority < 0), PRIMARY KEY", 1))
	conn.commit()

	conn = sqlite3.connect("rollback.db")
	conn.execute("INSERT INTO queue_table (queue, priority) VALUES (?, ?)", ("gold", 5))
	conn.commit()
	EOF
	flux python bad_template.py &&
	cat <<-EOF >snapshot_db.py
	import sqlite3
	import sys

	conn = sqlite3.connect(sys.argv[1])
	print("user_version:", conn.execute("PRAGMA user_version").fetchone()[0])
	for (name,) in conn.execute("SELECT name FROM sqlite_master ORDER BY name"):
	    print("object:", name)
	for col in conn.execute("PRAGMA table_info(queue_table)"):
	    print("queue_table column:", col[1])
	for row in conn.execute("SELECT * FROM queue_table ORDER BY queue"):
	    print("queue_table row:", tuple(row))
	EOF
'

test_expect_success 'a failed update leaves the DB unchanged' '
	flux python snapshot_db.py rollback.db >rollback_before.out &&
	test_must_fail flux account-update-db -p rollback.db \
		--new-db bad_template.db >rollback_update.out 2>&1 &&
	test_debug "cat rollback_update.out" &&
	grep "SQLite integrity error" rollback_update.out &&
	flux python snapshot_db.py rollback.db >rollback_after.out &&
	test_cmp rollback_before.out rollback_after.out
'

# associations imported with pop-db before it initialized usage tracking have
# no rows in job_usage_factor_table or job_usage_per_association_table and
# never accrue usage; update-db creates the missing rows
test_expect_success 'create a periodic DB with associations missing usage rows' '
	${REPAIR} setup repair_periodic.db periodic
'

test_expect_success 'update-db repairs missing usage rows in periodic mode' '
	start=$(date +%s) &&
	flux account-update-db -p repair_periodic.db &&
	${REPAIR} check repair_periodic.db periodic ${start}
'

test_expect_success 'repairing usage rows again in periodic mode changes nothing' '
	${REPAIR} snapshot repair_periodic.db >repair_periodic_before.out &&
	flux account-update-db -p repair_periodic.db &&
	${REPAIR} snapshot repair_periodic.db >repair_periodic_after.out &&
	test_cmp repair_periodic_before.out repair_periodic_after.out
'

test_expect_success 'a repaired association accrues completed job usage' '
	${REPAIR} add-job repair_periodic.db 5001 A &&
	flux account-update-usage -p repair_periodic.db &&
	check_db_value repair_periodic.db \
		"SELECT job_usage FROM association_table WHERE userid=5001" \
		100.0
'

test_expect_success 'a repaired current bin counts historical usage once' '
	${REPAIR} add-job repair_periodic.db 5003 A 50 &&
	flux account-update-usage -p repair_periodic.db &&
	check_db_value repair_periodic.db \
		"SELECT job_usage FROM association_table WHERE userid=5003" \
		450.0
'

test_expect_success 'create a continuous DB with associations missing usage rows' '
	${REPAIR} setup repair_continuous.db continuous
'

test_expect_success 'update-db repairs missing usage rows in continuous mode' '
	start=$(date +%s) &&
	flux account-update-db -p repair_continuous.db &&
	${REPAIR} check repair_continuous.db continuous ${start}
'

test_expect_success 'repairing usage rows again in continuous mode changes nothing' '
	${REPAIR} snapshot repair_continuous.db >repair_continuous_before.out &&
	flux account-update-db -p repair_continuous.db &&
	${REPAIR} snapshot repair_continuous.db >repair_continuous_after.out &&
	test_cmp repair_continuous_before.out repair_continuous_after.out
'

test_expect_success 'shut down flux-accounting service' '
	flux python -c "import flux; flux.Flux().rpc(\"accounting.shutdown_service\").get()"
'

test_done
