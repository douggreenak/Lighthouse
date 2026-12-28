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

#pragma once

#include <glib.h>

// whether an original can be read right now, asked in a way that cannot hang the caller: a share that has stopped
// answering holds every file call on it until the system gives up, which can be minutes or never
typedef enum mcp_reach_t
{
  MCP_REACH_OK,       // it is there
  MCP_REACH_MISSING,  // its folder answers and has other files, this one is not in it
  MCP_REACH_OFFLINE,  // the folder is gone, empty, fails or does not answer: a share or drive that is away
} mcp_reach_t;

mcp_reach_t mcp_reach_path(const char *path);

// the share or drive `path` is on, from its text and the mount table; the caller frees it
char *mcp_reach_share(const char *path);

// the sentence a client shows for a state that is not MCP_REACH_OK; the caller frees it
char *mcp_reach_message(mcp_reach_t state, const char *path);
