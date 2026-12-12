#!/bin/bash

test_description='test shell completion of flux-accounting commands'

. `dirname $0`/sharness.sh

DROPINS=${SHARNESS_TEST_SRCDIR}/../etc/bash-completion
FLUX_ACCOUNTING_DB=$(pwd)/FluxAccountingTest.db

# Automatic completion and flux.cli.optlint were added to flux-core
# together, so skip all tests if flux.cli.optlint is missing.
if ! flux python -c "import flux.cli.optlint" 2>/dev/null; then
	skip_all="flux-core does not support automatic completion"
	test_done
fi

export TEST_UNDER_FLUX_NO_JOB_EXEC=y
export TEST_UNDER_FLUX_SCHED_SIMPLE_MODE="limited=1"
test_under_flux 1 job -Slog-stderr-level=1

# Find the flux completion script of flux-core: in the directory of
# bash-completion, in the installed flux-core, or in its build tree
FLUX_BINDIR=$(dirname "$(command -v flux)")
for file in \
	$(pkg-config --variable=completionsdir bash-completion 2>/dev/null)/flux \
	$(pkg-config --variable=datarootdir flux-core 2>/dev/null)/bash-completion/completions/flux \
	$FLUX_BINDIR/../share/bash-completion/completions/flux \
	$FLUX_BINDIR/../../etc/completions/flux
do
	if test -f "$file"; then
		FLUX_COMPLETION=$file
		break
	fi
done

# Complete the words given as arguments, the last of which is the word
# being completed, with the flux completion and the drop-in files of this
# source tree. Print one candidate per line.
run_completion() {
	FLUX_BASH_COMPLETION_PATH=$DROPINS bash -c '
		source "$1"; shift
		COMP_WORDS=("$@")
		COMP_CWORD=$((${#COMP_WORDS[@]} - 1))
		COMP_LINE="$*"
		COMP_POINT=${#COMP_LINE}
		COMPREPLY=()
		_flux_complete flux
		if ((${#COMPREPLY[@]})); then
			printf "%s\n" "${COMPREPLY[@]}"
		fi
	' _ "$FLUX_COMPLETION" "$@"
}

test_expect_success 'the auto file lists every flux-accounting command' '
	ls ${SHARNESS_TEST_SRCDIR}/../src/cmd/flux-account*.py |
		sed "s|.*/flux-||; s|\.py$||" | sort >commands.expected &&
	grep -v "^#" ${DROPINS}/auto/flux-accounting | sort >commands.auto &&
	test_cmp commands.expected commands.auto
'
test_expect_success 'the flux completion script of flux-core is found' '
	test -n "$FLUX_COMPLETION" &&
	bash -c "source $FLUX_COMPLETION && declare -F _flux_complete_auto"
'
test_expect_success 'every command describes its command line' '
	flux python -m flux.cli.optlint --strict --allow-non-posix $(cat commands.auto)
'
test_expect_success 'type files complete nothing with no service' '
	run_completion flux account add-user --bank= >out.noservice &&
	test_must_be_empty out.noservice
'
test_expect_success 'create flux-accounting DB' '
	flux account -p ${FLUX_ACCOUNTING_DB} create-db
'
test_expect_success 'start flux-accounting service' '
	flux account-service -p ${FLUX_ACCOUNTING_DB} -t
'
test_expect_success 'add banks and projects' '
	flux account add-bank root 1 &&
	flux account add-bank --parent-bank=root physics 1 &&
	flux account add-bank --parent-bank=root chemistry 1 &&
	flux account add-project proj_a &&
	flux account add-project proj_b
'
test_expect_success 'subcommands are completed' '
	run_completion flux account add- >out.subcmds &&
	test_debug "cat out.subcmds" &&
	grep -x add-user out.subcmds &&
	grep -x add-bank out.subcmds &&
	test_must_fail grep -x view-user out.subcmds
'
test_expect_success 'options are completed' '
	run_completion flux account add-queue --max-sched-n >out.opts &&
	test_debug "cat out.opts" &&
	grep -x -- --max-sched-nodes-per-assoc= out.opts
'
test_expect_success 'BANK values are bank names' '
	run_completion flux account add-user --bank= >out.bank &&
	test_debug "cat out.bank" &&
	sort out.bank >out.bank.sorted &&
	printf "%s\n" chemistry physics root >bank.expected &&
	test_cmp bank.expected out.bank.sorted &&
	run_completion flux account view-bank ph >out.bank-arg &&
	grep -x physics out.bank-arg
'
test_expect_success 'a list of banks is completed' '
	run_completion flux account list-users --bank=physics,ch >out.banks &&
	test_debug "cat out.banks" &&
	grep -x physics,chemistry out.banks
'
test_expect_success 'PROJECT values are project names' '
	run_completion flux account edit-user --default-project= >out.project &&
	test_debug "cat out.project" &&
	sort out.project >out.project.sorted &&
	printf "%s\n" proj_a proj_b >project.expected &&
	test_cmp project.expected out.project.sorted
'
test_expect_success 'choices are completed' '
	run_completion flux account view-usage-report --time-unit= >out.unit &&
	test_debug "cat out.unit" &&
	grep -x hour out.unit &&
	grep -x sec out.unit
'
test_expect_success 'file arguments complete file names' '
	touch table1.csv &&
	run_completion flux account pop-db --csv-file=table >out.file &&
	test_debug "cat out.file" &&
	grep -x table1.csv out.file
'
test_expect_success 'flux submit --bank completes nothing for a user with no banks' '
	run_completion flux submit --bank= >out.submit-none &&
	test_debug "cat out.submit-none" &&
	test_must_be_empty out.submit-none
'
test_expect_success 'add the current user to banks physics and chemistry' '
	flux account add-user --username=$(id -un) --userid=$(id -u) \
		--bank=physics &&
	flux account add-user --username=$(id -un) --userid=$(id -u) \
		--bank=chemistry
'
test_expect_success 'flux submit --bank completes the banks of the user' '
	run_completion flux submit --bank= >out.submit &&
	test_debug "cat out.submit" &&
	sort out.submit >out.submit.sorted &&
	printf "%s\n" chemistry physics >submit.expected &&
	test_cmp submit.expected out.submit.sorted
'
test_expect_success 'flux submit --bank does not complete inactive associations' '
	flux account delete-user $(id -un) chemistry &&
	run_completion flux submit --bank= >out.submit-active &&
	test_debug "cat out.submit-active" &&
	echo physics >submit-active.expected &&
	test_cmp submit-active.expected out.submit-active
'
test_expect_success 'flux account estimate-priority --bank completes the banks of the user' '
	run_completion flux account estimate-priority --bank= >out.estimate &&
	test_debug "cat out.estimate" &&
	echo physics >estimate.expected &&
	test_cmp estimate.expected out.estimate
'
test_expect_success 'flux account commands still complete every bank' '
	run_completion flux account add-user --bank= >out.bank-all &&
	test_debug "cat out.bank-all" &&
	sort out.bank-all >out.bank-all.sorted &&
	test_cmp bank.expected out.bank-all.sorted &&
	run_completion flux account list-users --bank= >out.bank-list &&
	sort out.bank-list >out.bank-list.sorted &&
	test_cmp bank.expected out.bank-list.sorted
'
test_expect_success 'shut down flux-accounting service' '
	flux python -c "import flux; flux.Flux().rpc(\"accounting.shutdown_service\").get()"
'
test_done
