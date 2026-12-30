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

// sensor dust: small, round, darker blobs on an otherwise smooth part of a picture (sky, a wall)

typedef struct mcp_dust_spot_t
{
  float x, y;           // center, in fractions of the picture
  float source_x, source_y;     // a clean patch nearby to heal from
  float radius;         // fraction of the shorter side, with a little room around the speck
  float strength;       // how much darker than around it, for ranking
} mcp_dust_spot_t;

// find dust in a picture of 4 floats a pixel (display values 0..1). fills at most `max` spots, the strongest
// first, and returns how many
int mcp_dust_find(const float *rgba, int width, int height, mcp_dust_spot_t *out, int max);
