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

#include <json-glib/json-glib.h>

/** the folder that holds the companion web page (index.html and its files) */
void mcp_remote_set_webdir(const char *dir);

/** start the companion web server. port 0 picks a free one; an empty or NULL pin makes a new six digit one.
    returns the status object (see mcp_remote_status) or NULL with *err set */
JsonObject *mcp_remote_start(int port, const char *pin, char **err);

/** stop it: the port is closed and every browser has to sign in again */
void mcp_remote_stop(void);
/** after stop, before the engine is torn down: wait for the requests still being answered */
void mcp_remote_drain(void);

/** the app says what its open photo's sliders are at: { imgid, values: { key: number }, open } */
void mcp_remote_live_from_app(JsonObject *params);

/** something in the library changed: answer the browsers that are waiting */
void mcp_remote_poke(void);

/** { running, port, pin, urls[], clients } */
JsonObject *mcp_remote_status(void);
