AM_LDFLAGS = -module -shared $(CODE_COVERAGE_LDFLAGS)

AM_CPPFLAGS = -I$(top_srcdir) $(FLUX_CORE_CFLAGS)

AM_CXXFLAGS = $(CODE_COVERAGE_CXXFLAGS) -fPIC -shared

jobtapdir = \
  $(fluxlibdir)/job-manager/plugins/

jobtap_LTLIBRARIES = mf_priority.la resource_quotas.la
noinst_LTLIBRARIES = libmf_priority.la

libmf_priority_la_SOURCES = \
	mf_priority.cpp \
	priorities.cpp \
	priorities.hpp \
	accounting.cpp \
	jj.cpp \
	job.cpp
libmf_priority_la_CPPFLAGS = $(AM_CPPFLAGS) -I$(top_srcdir)/src/plugins
libmf_priority_la_LDFLAGS = -static

mf_priority_la_SOURCES =
# Tell Automake to use the C++ linker for this source-free module.
nodist_EXTRA_mf_priority_la_SOURCES = mf_priority.cpp
mf_priority_la_LIBADD = libmf_priority.la
mf_priority_la_LDFLAGS = $(fluxplugin_ldflags) -module

resource_quotas_la_SOURCES = resource_quotas.cpp jj.cpp
resource_quotas_la_CPPFLAGS = $(AM_CPPFLAGS) -I$(top_srcdir)/src/plugins
resource_quotas_la_LDFLAGS = $(fluxplugin_ldflags) -module
