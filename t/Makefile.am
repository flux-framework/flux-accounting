AM_LDFLAGS = \
	$(CODE_COVERAGE_LIBS)

check_LTLIBRARIES = \
	cancel-on-event.la \
	expand-job-resources.la \
	hold-cleanup.la \
	mf-priority-update-fail.la
cancel_on_event_la_SOURCES = plugins/cancel-on-event.c
cancel_on_event_la_CPPFLAGS = $(FLUX_CORE_CFLAGS)
cancel_on_event_la_LDFLAGS = $(fluxplugin_ldflags) -module -rpath /nowhere
cancel_on_event_la_LIBADD = $(FLUX_CORE_LIBS)

hold_cleanup_la_SOURCES = plugins/hold-cleanup.c
hold_cleanup_la_CPPFLAGS = $(FLUX_CORE_CFLAGS)
hold_cleanup_la_LDFLAGS = $(fluxplugin_ldflags) -module -rpath /nowhere
hold_cleanup_la_LIBADD = $(FLUX_CORE_LIBS)

expand_job_resources_la_SOURCES = plugins/expand-job-resources.c
expand_job_resources_la_CPPFLAGS = $(FLUX_CORE_CFLAGS) $(JANSSON_CFLAGS)
expand_job_resources_la_LDFLAGS = $(fluxplugin_ldflags) -module -rpath /nowhere
expand_job_resources_la_LIBADD = $(FLUX_CORE_LIBS) $(JANSSON_LIBS)

# Wrap bank_info attachment in this check-only build of mf_priority.
mf_priority_update_fail_la_SOURCES = \
	plugins/mf-priority-update-fail.cpp \
	../src/plugins/mf_priority.cpp \
	../src/plugins/priorities.cpp \
	../src/plugins/accounting.cpp \
	../src/plugins/jj.cpp \
	../src/plugins/job.cpp
mf_priority_update_fail_la_CPPFLAGS = \
	-I$(top_srcdir) -I$(top_srcdir)/src/plugins \
	$(FLUX_CORE_CFLAGS) $(JANSSON_CFLAGS)
mf_priority_update_fail_la_LDFLAGS = \
	$(fluxplugin_ldflags) -module -avoid-version -rpath /nowhere \
	-Wl,--wrap=flux_jobtap_job_aux_set
mf_priority_update_fail_la_LIBADD = $(FLUX_CORE_LIBS) $(JANSSON_LIBS)

# This list is included in both TESTS and dist_check_SCRIPTS.
TESTSCRIPTS = \
	t0000-sharness.t \
	t1001-mf-priority-basic.t \
	t1002-mf-priority-small-no-tie.t \
	t1003-mf-priority-small-tie.t \
	t1004-mf-priority-small-tie-all.t \
	t1005-max-jobs-limits.t \
	t1006-update-fshare.t \
	t1007-flux-account-users.t \
	t1008-mf-priority-update.t \
	t1009-pop-db.t \
	t1011-job-archive-interface.t \
	t1012-mf-priority-load.t \
	t1013-mf-priority-queues.t \
	t1014-mf-priority-dne.t \
	t1015-mf-priority-urgency.t \
	t1016-export-db.t \
	t1017-update-db.t \
	t1018-mf-priority-disable-entry.t \
	t1019-mf-priority-info-fetch.t \
	t1020-mf-priority-issue262.t \
	t1021-mf-priority-issue332.t \
	t1022-mf-priority-issue346.t \
	t1023-flux-account-banks.t \
	t1024-flux-account-queues.t \
	t1025-flux-account-projects.t \
	t1026-flux-account-perms.t \
	t1027-mf-priority-issue376.t \
	t1028-mf-priority-issue385.t \
	t1029-mf-priority-default-bank.t \
	t1030-mf-priority-update-queue.t \
	t1031-mf-priority-issue406.t \
	t1032-mf-priority-update-bank.t \
	t1033-mf-priority-update-job.t \
	t1034-mf-priority-config.t \
	t1035-flux-account-scrub-old-jobs.t \
	t1036-hierarchy-small-no-tie-db.t \
	t1037-hierarchy-small-tie-db.t \
	t1038-hierarchy-small-tie-all-db.t \
	t1039-issue476.t \
	t1040-mf-priority-projects.t \
	t1041-view-jobs-by-project.t \
	t1042-issue508.t \
	t1043-view-jobs-by-bank.t \
	t1044-mf-priority-resource-limits.t \
	t1045-issue478.t \
	t1046-issue565.t \
	t1047-issue564.t \
	t1048-issue575.t \
	t1049-issue580.t \
	t1050-mf-priority-update-on-reload.t \
	t1051-list-users.t \
	t1052-mf-priority-queue-limits.t \
	t1053-issue631.t \
	t1054-mf-priority-bank-priorities.t \
	t1055-flux-account-priorities.t \
	t1056-mf-priority-urgency-factor.t \
	t1057-flux-account-jobs.t \
	t1058-flux-account-visuals.t \
	t1059-issue685.t \
	t1060-mf-priority-queue-usage.t \
	t1061-flux-account-edit-all-users.t \
	t1062-mf-priority-queue-resource-limits.t \
	t1063-issue709.t \
	t1064-store-job-duration.t \
	t1065-view-jobs-by-duration.t \
	t1066-view-bank-concise.t \
	t1067-mf-priority-issue733.t \
	t1068-mf-priority-queues-projects-query.t \
	t1069-duration-delta.t \
	t1070-issue749.t \
	t1071-issue754.t \
	t1072-sync-uids.t \
	t1073-mf-priority-init-basic.t \
	t1074-mf-priority-init-depend.t \
	t1075-custom-usage-reporting.t \
	t1076-cmds-short-options.t \
	t1077-max-sched-jobs-basic.t \
	t1078-mf-priority-sched-dependencies.t \
	t1079-issue809.t \
	t1080-clear-usage.t \
	t1081-view-job-records-jobid-formats.t \
	t1082-max-sched-jobs-queue-basic.t \
	t1083-mf-priority-queue-sched-dependency.t \
	t1084-issue849.t \
	t1085-issue850.t \
	t1086-view-job-records-dynamic-width.t \
	t1087-max-sched-resources-queue-basic.t \
	t1088-issue874.t \
	t1089-update-fshare-large-usage.t \
	t1090-mf-priority-assoc-partial-release.t \
	t1091-mf-priority-queue-partial-release.t \
	t1092-mf-priority-afterany-partial-release.t \
	t1093-config-table-commands.t \
	t1094-edit-user-properties.t \
	t1095-max-sched-resources-queue-dependency.t \
	t1096-flux-account-bank-info.t \
	t1097-mf-priority-unknown-queues.t \
	t1098-fairshare-emulate.t \
	t1099-export-db-fairshare.t \
	t1100-issue925.t \
	t1101-max-resources-queue-sched.t \
	t1102-per-queue-max-sched-resources-basic.t \
	t1103-mf-priority-memo-events.t \
	t1104-create-db-config.t \
	t1105-resource-quotas.t \
	t1106-mf-priority-priority-release.t \
	t1107-rebuild-project-usage.t \
	t1108-mf-priority-global-release-sweep.t \
	t1109-issue982.t \
	t1110-issue987.t \
	t1111-continuous-usage-decay.t \
	t1112-issue999.t \
	t1113-estimate-priority.t \
	t1114-issue1007.t \
	t1115-bash-completion.t \
	t1116-issue1025.t \
	t1117-issue1030.t \
	t1118-mf-priority-resource-recount.t \
	t1119-mf-priority-held-job-tracking.t \
	t5000-valgrind.t \
	python/t1000-example.py \
	python/t1001_db.py \
	python/t1002_user_cmds.py \
	python/t1003_bank_cmds.py \
	python/t1004_queue_cmds.py \
	python/t1005_project_cmds.py \
	python/t1006_job_archive.py \
	python/t1007_formatter.py \
	python/t1008_banks_output.py \
	python/t1009_users_output.py \
	python/t1010_issue631.py \
	python/t1011_priorities.py \
	python/t1012_visuals.py \
	python/t1013_issue802.py \
	python/t1014_clear_usage.py \
	python/t1015_issue815.py \
	python/t1016_issue853.py \
	python/t1017_config_cmds.py \
	python/t1018_job_usage_custom_bins.py \
	python/t1019_recalculate_usage.py \
	python/t1020_edit_user_properties.py \
	python/t1021_bank_info.py \
	python/t1022_job_record_ncores_ngpus.py \
	python/t1023_weighted_usage.py \
	python/t1024_accounting_config.py \
	python/t1025_project_usage.py \
	python/t1026_continuous_decay.py \
	python/t1027_issue1003.py \
	python/t1028_job_record_jobname.py \
	python/t1029_util.py \
	python/t1030_issue1025.py

dist_check_SCRIPTS = \
	$(TESTSCRIPTS) \
	pycotap \
	scripts \
	valgrind/valgrind-workload.sh \
	valgrind/workload.d/job

dist_check_DATA = \
	valgrind/valgrind.supp

TESTS = $(TESTSCRIPTS)

EXTRA_DIST= \
	aggregate-results.sh \
	sharness.sh \
	sharness.d \
	rc \
	expected

clean-local:
	rm -fr trash-directory.* test-results .prove *.broker.log */*.broker.log *.output

AM_TESTS_ENVIRONMENT = \
	export PYTHONPATH="$(abs_top_srcdir)/src/bindings/python/:$(abs_top_srcdir)/t/pycotap:$(PYTHON_SITE_PKG):$$PYTHONPATH";\
	export PYTHON="${PYTHON}";

TEST_EXTENSIONS = .t
T_LOG_DRIVER = env AM_TAP_AWK='$(AWK)' $(SHELL) \
        $(top_srcdir)/config/tap-driver.sh
