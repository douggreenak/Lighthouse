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
#include <json-glib/json-glib.h>
#include <stdint.h>

// soft proofing: show on screen how an sRGB export of the picture would come out on a printer, paper or other screen

// the profiles that can be proofed: [{"name":…,"path":…}], the installed ICC files plus sRGB and Adobe RGB
JsonNode *mcp_proof_profiles(void);

// turn pixels (8-bit blue, green, red, unused; sRGB) into how `profile` would show them. `profile` is a path from
// the list or "adobergb"/"srgb". `relative` picks the relative colorimetric intent over perceptual; `warn` paints
// what the profile cannot reproduce gray. returns FALSE with a reason when the profile cannot be used
gboolean mcp_proof_apply(uint8_t *bgrx, int width, int height, int stride, const char *profile, gboolean relative,
                         gboolean warn, char **err);

// a screen's own ICC profile. which space to draw in before converting to it: 0 when it cannot be used, 1 Display P3,
// 2 Adobe RGB (screens whose green reaches past P3's)
int mcp_screen_space(const char *path);
// turn pixels (as for a proof) from the space `from` (a cmsHPROFILE) into the screen's, in place
gboolean mcp_screen_apply(uint8_t *bgrx, int width, int height, int stride, void *from, const char *path);
