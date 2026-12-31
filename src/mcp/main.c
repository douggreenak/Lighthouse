/*
    This file is part of darktable,
    Copyright (C) 2026 darktable developers.

    darktable is free software: you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation, either version 3 of the License, or
    (at your option) any later version.

    darktable is distributed in the hope that it will be useful,
    but WITHOUT ANY WARRANTY; without even the implied warranty of
    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
    GNU General Public License for more details.

    You should have received a copy of the GNU General Public License
    along with darktable.  If not, see <http://www.gnu.org/licenses/>.
*/

#include "common/darktable.h"
#include "control/conf.h"
#include "common/file_location.h"
#include "mcp/dt_bridge.h"
#include "mcp/mcp_jsonrpc.h"
#include "mcp/mcp_remote.h"
#include "mcp/mcp_tools.h"

#include <glib.h>
#include <glib/gi18n.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <signal.h>
#if defined(__linux__) || defined(__APPLE__)
#include <execinfo.h>
#define LH_HAVE_BACKTRACE 1
#endif
#ifdef __APPLE__
#include <mach-o/dyld.h>
#endif

#ifdef _WIN32
#include "win/main_wrapper.h" // provides wmain() for the -municode CRT entry
#endif

static gboolean _has_flag(char **argv, int argc, const char *flag)
{
  for(int i = 0; i < argc; i++)
    if(!g_strcmp0(argv[i], flag)) return TRUE;
  return FALSE;
}

static gboolean _has_conf(char **argv, int argc, const char *key_prefix)
{
  for(int i = 0; i + 1 < argc; i++)
    if(!g_strcmp0(argv[i], "--conf")
       && g_str_has_prefix(argv[i + 1], key_prefix))
      return TRUE;
  return FALSE;
}

extern __thread char mcp_current_tool[48];

#ifdef LH_HAVE_BACKTRACE
// a crash leaves its trace in the engine's own words on stderr, which the client keeps in engine-crash.log: the signal, the
// tool that was running and where in the code it was, so a crash on someone else's computer can be found without their
// having a debugger. (darktable's own handler only helps where gdb is installed.) Only async-signal-safe calls after the first.
static void _crash_report(int sig)
{
  static volatile sig_atomic_t again = 0;
  if(!again)
  {
    again = 1;
    char head[256];
    const int n = snprintf(head, sizeof(head), "\n*** lighthouse-engine crashed: signal %d while running '%s' (%s) ***\n", sig,
                           mcp_current_tool[0] ? mcp_current_tool : "no tool", darktable_package_string);
    if(n > 0) { const ssize_t w = write(STDERR_FILENO, head, (size_t)n); (void)w; }
    void *frames[64];
    const int depth = backtrace(frames, 64);
    backtrace_symbols_fd(frames, depth, STDERR_FILENO);
  }
  signal(sig, SIG_DFL);
  raise(sig);        // end the way the system would have, so the exit status and any core file say the same
}

static void _install_crash_report(void)
{
  void *warm[4];
  backtrace(warm, 4);          // the first call loads the unwinder, which must not happen inside the handler
  const int sigs[] = { SIGSEGV, SIGBUS, SIGFPE, SIGILL, SIGABRT };
  for(size_t i = 0; i < sizeof(sigs) / sizeof(sigs[0]); i++) signal(sigs[i], _crash_report);
}
#endif

int main(int argc, char **argv)
{
  dt_loc_init(NULL, NULL, NULL, NULL, NULL, NULL);
  char localedir[PATH_MAX] = { 0 };
  dt_loc_get_localedir(localedir, sizeof(localedir));
  bindtextdomain(GETTEXT_PACKAGE, localedir);
  bind_textdomain_codeset(GETTEXT_PACKAGE, "UTF-8");
  textdomain(GETTEXT_PACKAGE);

  // everything after "--core" is forwarded verbatim to dt_init, so all darktable
  // core options (--configdir, --cachedir, --library, --conf, -d, ...) work as
  // they do for darktable itself
  int core_start = argc;
  for(int i = 1; i < argc; i++)
    if(!g_strcmp0(argv[i], "--core")) { core_start = i + 1; break; }
  const int n_core = argc - core_start;
  char **core = (n_core > 0) ? &argv[core_start] : NULL;

  // --read-only is ours, and everything past --core goes to dt_init, which
  // answers an option it does not know with its whole usage text
  if(_has_flag(core, n_core, "--read-only"))
  {
    fprintf(stderr, "darktable-mcp: --read-only belongs before --core;"
                    " usage: darktable-mcp [--read-only]"
                    " [--core <darktable options>]\n");
    return 1;
  }
  const gboolean read_only = _has_flag(argv, core_start, "--read-only");

  // inject defaults only when the user named neither: both mean "touch
  // nothing". naming a real library opts into persistence, so their own
  // preference applies there
  GPtrArray *m = g_ptr_array_new();
  g_ptr_array_add(m, (gpointer)"darktable-mcp");
  const gboolean adhoc = !_has_flag(core, n_core, "--library")
                      && !_has_flag(core, n_core, "--configdir");
  if(adhoc)
  {
    g_ptr_array_add(m, (gpointer)"--library");
    g_ptr_array_add(m, (gpointer)":memory:");
  }
  if(adhoc && !_has_conf(core, n_core, "write_sidecar_files="))
  {
    g_ptr_array_add(m, (gpointer)"--conf");
    g_ptr_array_add(m, (gpointer)"write_sidecar_files=never");
  }
#ifdef __APPLE__
  // inside Lighthouse.app the engine is in Contents/MacOS and its data and modules are in Contents/Resources;
  // look there when the caller did not say where they are
  gchar *bundle_data = NULL, *bundle_modules = NULL;
  if(!_has_flag(core, n_core, "--datadir") && !_has_flag(core, n_core, "--moduledir"))
  {
    char exe[PATH_MAX] = { 0 };
    uint32_t exe_len = sizeof(exe);
    char real[PATH_MAX];
    if(_NSGetExecutablePath(exe, &exe_len) == 0 && realpath(exe, real))
    {
      gchar *macos = g_path_get_dirname(real);
      bundle_data = g_build_filename(macos, "..", "Resources", "share", "darktable", NULL);
      bundle_modules = g_build_filename(macos, "..", "Resources", "lib", "darktable", NULL);
      g_free(macos);
      if(g_file_test(bundle_data, G_FILE_TEST_IS_DIR) && g_file_test(bundle_modules, G_FILE_TEST_IS_DIR))
      {
        g_ptr_array_add(m, (gpointer)"--datadir");
        g_ptr_array_add(m, bundle_data);
        g_ptr_array_add(m, (gpointer)"--moduledir");
        g_ptr_array_add(m, bundle_modules);
      }
    }
  }
#endif
  for(int i = 0; i < n_core; i++) g_ptr_array_add(m, core[i]);
  const int m_argc = m->len;
  char **m_arg = (char **)m->pdata;

  // keep the protocol channel clean: libdarktable prints to stdout in places, so
  // reserve the real stdout for JSON-RPC responses and give darktable stderr
  fflush(stdout);
  const int saved_fd = dup(STDOUT_FILENO);
  FILE *proto_out = fdopen(saved_fd, "w");
  dup2(STDERR_FILENO, STDOUT_FILENO);

  if(dt_init(m_argc, m_arg, FALSE, TRUE, NULL))
  {
    fprintf(stderr, "darktable-mcp: dt_init failed\n");
    g_ptr_array_free(m, TRUE);
    return 1;
  }

  // a photo's edits, ratings and labels live in the project's library; a sidecar file beside the original is written only
  // when the caller asks for one (the write_sidecars tool), so by default the folder the photos are in is left alone.
  // set here, not with --conf: darktable will not change a setting that was given on the command line, and the tool
  // has to lift it for a moment
  if(!_has_conf(core, n_core, "write_sidecar_files="))
    dt_conf_set_string("write_sidecar_files", "never");

  dt_bridge_watch_originals();
  dt_bridge_project_fixup();
#ifdef LH_HAVE_BACKTRACE
  _install_crash_report();     // after dt_init, which sets handlers of its own
#endif
#ifndef _WIN32
  // a client that is closed with its terminal (SIGHUP) takes the engine with it; darktable ignores the signal
  signal(SIGHUP, SIG_DFL);
#endif

  // tool descriptions and schemas live in the data folder, editable without a rebuild
  char datadir[PATH_MAX] = { 0 };
  dt_loc_get_datadir(datadir, sizeof(datadir));
  // refuse anything that would change the library; the other valve, an
  // in-memory catalog, also costs access to the user's images
  dt_bridge_set_read_only(read_only);

  // an engine copied out of its tree has no data and no processing modules.
  // it would still start, then crash in the pixelpipe on the first render, so
  // say what is missing now. both are found relative to the binary
  // (../share/darktable and ../lib/darktable), or by --datadir and --moduledir
  gchar *tools_file = g_build_filename(datadir, "mcp_tools.json", NULL);
  const gboolean no_tools = mcp_tools_load(tools_file) < 0;
  if(no_tools || !darktable.iop)
  {
    fprintf(stderr,
            "lighthouse-engine: cannot find its %s%s%s.\n"
            "  data folder: %s\n  modules folder: %s\n"
            "  Run an installed copy of Lighthouse (ninja install), or point the engine\n"
            "  at them with --datadir and --moduledir.\n",
            no_tools ? "data files" : "", no_tools && !darktable.iop ? " and " : "",
            darktable.iop ? "" : "processing modules", datadir, darktable.plugindir);
    g_free(tools_file);
    dt_cleanup();
    if(proto_out) fflush(proto_out);
    g_ptr_array_free(m, TRUE);
    return 2;
  }
  g_free(tools_file);
  {
    gchar *web = g_build_filename(datadir, "remote", NULL);
    mcp_remote_set_webdir(web);
    g_free(web);
  }

  dt_bridge_preview_sweep();
  mcp_jsonrpc_loop(stdin, proto_out ? proto_out : stdout);
  // a tablet's save or thumbnail may still be running: nothing is torn down under it
  mcp_remote_stop();
  mcp_remote_drain();
  dt_bridge_denoise_shutdown();
  dt_bridge_ai_release();
  dt_bridge_preview_release();

  dt_cleanup();
  if(proto_out) fflush(proto_out);
  g_ptr_array_free(m, TRUE);
  return 0;
}
