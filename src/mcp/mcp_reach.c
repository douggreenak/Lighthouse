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

#include "mcp_reach.h"

#include <errno.h>
#include <glib/gstdio.h>
#include <stdlib.h>
#include <string.h>

// how long a folder may take to answer before it counts as away. LIGHTHOUSE_REACH_MS overrides it, for tests
#define REACH_WAIT_MS 4000

typedef struct reach_probe_t
{
  char *path;
  char *share;
  mcp_reach_t state;
  gboolean done;
  int refs;  // the probe's thread and each caller waiting for it
} reach_probe_t;

static GMutex _lock;
static GCond _done;
// share -> its last probe while that is still running. one thread at most is left stuck on a dead share
static GHashTable *_running = NULL;

// the share or drive `path` is on, found from the text and the mount table alone: asking the disk could hang
char *mcp_reach_share(const char *path)
{
#ifdef _WIN32
  if((path[0] == '\\' || path[0] == '/') && (path[1] == '\\' || path[1] == '/'))
  {
    // \\server\share
    const char *p = path + 2;
    for(int part = 0; part < 2 && *p; part++)
    {
      p += strcspn(p, "\\/");
      if(part == 0 && *p) p++;
    }
    return g_strndup(path, p - path);
  }
  return g_strndup(path, 2);
#else
#ifdef __APPLE__
  if(g_str_has_prefix(path, "/Volumes/"))
    return g_strndup(path, 9 + strcspn(path + 9, "/"));
#else
  const char *gvfs = strstr(path, "/gvfs/");
  if(gvfs) return g_strndup(path, gvfs + 6 - path + strcspn(gvfs + 6, "/"));
  gchar *mounts = NULL;
  if(g_file_get_contents("/proc/mounts", &mounts, NULL, NULL))
  {
    char *best = NULL;
    size_t best_len = 0;
    gchar **lines = g_strsplit(mounts, "\n", -1);
    for(int i = 0; lines[i]; i++)
    {
      gchar **f = g_strsplit(lines[i], " ", 3);
      if(f[0] && f[1])
      {
        // spaces and the like are written as octal escapes, which g_strcompress reads
        gchar *m = g_strcompress(f[1]);
        const size_t n = strlen(m);
        if(n > best_len && !strncmp(path, m, n) && (n == 1 || path[n] == '/' || !path[n]))
        {
          g_free(best);
          best = m;
          best_len = n;
        }
        else
          g_free(m);
      }
      g_strfreev(f);
    }
    g_strfreev(lines);
    g_free(mounts);
    if(best && best_len > 1) return best;
    g_free(best);
  }
#endif
  return g_path_get_dirname(path);
#endif
}

static gboolean _has_entries(const char *folder)
{
  GDir *dir = g_dir_open(folder, 0, NULL);
  const gboolean any = dir && g_dir_read_name(dir) != NULL;
  if(dir) g_dir_close(dir);
  return any;
}

static mcp_reach_t _ask_disk(const char *path, const char *share)
{
  GStatBuf st;
  if(!g_stat(path, &st)) return MCP_REACH_OK;
  if(errno != ENOENT) return MCP_REACH_OFFLINE;
  // a drive letter, a server or a volume that is not there at all
  if(g_path_is_absolute(share) && !g_file_test(share, G_FILE_TEST_EXISTS)) return MCP_REACH_OFFLINE;
  // the nearest folder that still exists: empty, it is the mount folder an unmounted share leaves behind
  gchar *folder = g_path_get_dirname(path);
  while(g_stat(folder, &st))
  {
    gchar *up = g_path_get_dirname(folder);
    const gboolean top = !strcmp(up, folder);
    g_free(folder);
    folder = up;
    if(top) break;
  }
  const gboolean alive = _has_entries(folder);
  g_free(folder);
  return alive ? MCP_REACH_MISSING : MCP_REACH_OFFLINE;
}

// called with _lock held
static void _unref(reach_probe_t *p)
{
  if(--p->refs) return;
  g_free(p->path);
  g_free(p->share);
  g_free(p);
}

static gpointer _probe_thread(gpointer data)
{
  reach_probe_t *p = data;
  const mcp_reach_t state = _ask_disk(p->path, p->share);
  g_mutex_lock(&_lock);
  p->state = state;
  p->done = TRUE;
  g_cond_broadcast(&_done);
  _unref(p);
  g_mutex_unlock(&_lock);
  return NULL;
}

mcp_reach_t mcp_reach_path(const char *path)
{
  if(!path || !*path) return MCP_REACH_MISSING;
  const char *env = g_getenv("LIGHTHOUSE_REACH_MS");
  const int wait_ms = env && atoi(env) > 0 ? atoi(env) : REACH_WAIT_MS;
  char *share = mcp_reach_share(path);

  g_mutex_lock(&_lock);
  if(!_running) _running = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, NULL);
  mcp_reach_t state = MCP_REACH_OFFLINE;
  reach_probe_t *p = g_hash_table_lookup(_running, share);
  // a probe that ran out of time and is still out there: the share is still away, so say so at once
  if(p && !p->done)
  {
    g_mutex_unlock(&_lock);
    g_free(share);
    return MCP_REACH_OFFLINE;
  }
  if(p)
  {
    g_hash_table_remove(_running, share);
    _unref(p);
  }

  p = g_new0(reach_probe_t, 1);
  p->path = g_strdup(path);
  p->share = g_strdup(share);
  p->refs = 2;  // this caller and the thread
  g_thread_unref(g_thread_new("reach", _probe_thread, p));
  const gint64 until = g_get_monotonic_time() + wait_ms * G_TIME_SPAN_MILLISECOND;
  while(!p->done && g_cond_wait_until(&_done, &_lock, until)) {}
  if(p->done)
  {
    state = p->state;
    _unref(p);
  }
  else if(!g_hash_table_contains(_running, share))
    g_hash_table_insert(_running, g_strdup(share), p);  // the table takes this caller's reference
  else
    _unref(p);
  g_mutex_unlock(&_lock);
  g_free(share);
  return state;
}

char *mcp_reach_message(mcp_reach_t state, const char *path)
{
  gchar *folder = g_path_get_dirname(path ? path : "");
  char *out = state == MCP_REACH_OFFLINE
    ? g_strdup_printf("offline: %s cannot be reached. check that the network share or drive is connected", folder)
    : g_strdup_printf("missing: %s is not there. it was moved, renamed or deleted", path);
  g_free(folder);
  return out;
}
