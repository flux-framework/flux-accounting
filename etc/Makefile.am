#if HAVE_SYSTEMD
systemdsystemunit_DATA = flux-accounting.service
#endif

EXTRA_DIST = accounting.toml.example

fluxbashcompletiondir = @fluxbashcompletiondir@
fluxbashcompletionautodir = $(fluxbashcompletiondir)/auto
dist_fluxbashcompletionauto_DATA = bash-completion/auto/flux-accounting
fluxbashcompletiontypesdir = $(fluxbashcompletiondir)/types
dist_fluxbashcompletiontypes_DATA = \
	bash-completion/types/BANK \
	bash-completion/types/PROJECT
