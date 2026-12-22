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

// A small QR code writer (ISO/IEC 18004), enough for the companion's address. It lives in the engine so the three
// apps draw the same code and none of them needs a library for it

#include "mcp_qr.h"

#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#define QR_MAX 41   // version 6

// error correction level M, versions 1 to 6; the blocks of each of these versions are all the same size
static const int _data_words[] = { 16, 28, 44, 64, 86, 108 };
static const int _ecc_words[]  = { 10, 16, 26, 18, 24, 16 };   // per block
static const int _blocks[]     = { 1, 1, 1, 2, 2, 4 };

typedef struct
{
  int size;
  uint8_t dark[QR_MAX][QR_MAX];
  uint8_t fixed[QR_MAX][QR_MAX];   // finder, timing and format modules, which carry no data and are not masked
} _qr_t;

// multiplication in GF(256) with the QR polynomial x^8 + x^4 + x^3 + x^2 + 1
static uint8_t _mul(uint8_t a, uint8_t b)
{
  int r = 0;
  for(int i = 7; i >= 0; i--)
  {
    r = (r << 1) ^ ((r >> 7) * 0x11d);
    r ^= ((b >> i) & 1) * a;
  }
  return (uint8_t)r;
}

// the Reed-Solomon remainder of `data`: `n` error correction words
static void _ecc(const uint8_t *data, const int len, uint8_t *out, const int n)
{
  uint8_t gen[32] = { 0 };
  gen[n - 1] = 1;
  uint8_t root = 1;
  for(int i = 0; i < n; i++)
  {
    for(int j = 0; j < n; j++)
    {
      gen[j] = _mul(gen[j], root);
      if(j + 1 < n) gen[j] ^= gen[j + 1];
    }
    root = _mul(root, 2);
  }
  memset(out, 0, n);
  for(int i = 0; i < len; i++)
  {
    const uint8_t f = data[i] ^ out[0];
    memmove(out, out + 1, n - 1);
    out[n - 1] = 0;
    for(int j = 0; j < n; j++) out[j] ^= _mul(gen[j], f);
  }
}

static void _set(_qr_t *q, const int x, const int y, const int dark)
{
  if(x < 0 || y < 0 || x >= q->size || y >= q->size) return;
  q->dark[y][x] = dark ? 1 : 0;
  q->fixed[y][x] = 1;
}

// the 15 format bits: level M (00) and the mask, with their BCH code
static void _format(_qr_t *q, const int mask)
{
  int rem = mask;
  for(int i = 0; i < 10; i++) rem = (rem << 1) ^ ((rem >> 9) * 0x537);
  const int bits = ((mask << 10) | rem) ^ 0x5412;
  const int n = q->size;
  for(int i = 0; i <= 5; i++) _set(q, 8, i, (bits >> i) & 1);
  _set(q, 8, 7, (bits >> 6) & 1);
  _set(q, 8, 8, (bits >> 7) & 1);
  _set(q, 7, 8, (bits >> 8) & 1);
  for(int i = 9; i < 15; i++) _set(q, 14 - i, 8, (bits >> i) & 1);
  for(int i = 0; i < 8; i++) _set(q, n - 1 - i, 8, (bits >> i) & 1);
  for(int i = 8; i < 15; i++) _set(q, 8, n - 15 + i, (bits >> i) & 1);
  _set(q, 8, n - 8, 1);
}

static int _masked(const int mask, const int x, const int y)
{
  switch(mask)
  {
    case 0: return (x + y) % 2 == 0;
    case 1: return y % 2 == 0;
    case 2: return x % 3 == 0;
    case 3: return (x + y) % 3 == 0;
    case 4: return (x / 3 + y / 2) % 2 == 0;
    case 5: return x * y % 2 + x * y % 3 == 0;
    case 6: return (x * y % 2 + x * y % 3) % 2 == 0;
    default: return ((x + y) % 2 + x * y % 3) % 2 == 0;
  }
}

// how hard the pattern is to read: long runs, solid blocks and an uneven share of dark (the standard's four rules)
static int _penalty(const _qr_t *q)
{
  const int n = q->size;
  int score = 0, dark = 0;
  for(int dir = 0; dir < 2; dir++)
    for(int a = 0; a < n; a++)
    {
      int run = 0, last = -1;
      for(int b = 0; b < n; b++)
      {
        const int v = dir ? q->dark[b][a] : q->dark[a][b];
        run = v == last ? run + 1 : 1;
        last = v;
        if(run == 5) score += 3;
        else if(run > 5) score += 1;
      }
    }
  // rule 3: anything that looks like a finder pattern (1011101 with four light modules beside it)
  for(int dir = 0; dir < 2; dir++)
    for(int a = 0; a < n; a++)
    {
      int window = 0;
      for(int b = 0; b < n + 4; b++)   // four light modules of margin on each side
      {
        const int v = b < n ? (dir ? q->dark[b][a] : q->dark[a][b]) : 0;
        window = ((window << 1) | v) & 0x7ff;
        if(b >= 6 && (window == 0x05d || window == 0x5d0)) score += 40;
      }
    }
  for(int y = 0; y < n; y++)
    for(int x = 0; x < n; x++)
    {
      dark += q->dark[y][x];
      if(x + 1 < n && y + 1 < n && q->dark[y][x] == q->dark[y][x + 1] && q->dark[y][x] == q->dark[y + 1][x]
         && q->dark[y][x] == q->dark[y + 1][x + 1])
        score += 3;
    }
  return score + abs(dark * 20 / (n * n) - 10) * 10;
}

JsonArray *mcp_qr_rows(const char *text)
{
  const int len = text ? (int)strlen(text) : 0;
  int v = 0;
  while(v < 6 && len + 2 > _data_words[v]) v++;
  if(len == 0 || v == 6) return NULL;

  // mode (byte), length, the bytes, a terminator, then the standard's filler
  const int words = _data_words[v];
  uint8_t data[108] = { 0 };
  data[0] = (uint8_t)(0x40 | (len >> 4));
  data[1] = (uint8_t)(len << 4);
  for(int i = 0; i < len; i++)
  {
    const uint8_t c = (uint8_t)text[i];
    data[i + 1] |= c >> 4;
    data[i + 2] = (uint8_t)(c << 4);
  }
  for(int i = len + 2, pad = 0xec; i < words; i++, pad ^= 0xec ^ 0x11) data[i] = (uint8_t)pad;

  // the blocks' words interleaved, data first, then error correction
  const int blocks = _blocks[v], per = words / blocks, n_ecc = _ecc_words[v];
  uint8_t ecc[4][32], all[200];
  for(int b = 0; b < blocks; b++) _ecc(data + b * per, per, ecc[b], n_ecc);
  int total = 0;
  for(int i = 0; i < per; i++)
    for(int b = 0; b < blocks; b++) all[total++] = data[b * per + i];
  for(int i = 0; i < n_ecc; i++)
    for(int b = 0; b < blocks; b++) all[total++] = ecc[b][i];

  _qr_t q;
  memset(&q, 0, sizeof(q));
  q.size = 17 + 4 * (v + 1);
  const int size = q.size;
  for(int i = 0; i < size; i++)
  {
    _set(&q, 6, i, i % 2 == 0);
    _set(&q, i, 6, i % 2 == 0);
  }
  const int finder[3][2] = { { 3, 3 }, { size - 4, 3 }, { 3, size - 4 } };
  for(int f = 0; f < 3; f++)
    for(int dy = -4; dy <= 4; dy++)
      for(int dx = -4; dx <= 4; dx++)
      {
        const int d = MAX(abs(dx), abs(dy));
        _set(&q, finder[f][0] + dx, finder[f][1] + dy, d != 2 && d != 4);
      }
  if(v > 0)   // one alignment pattern from version 2 on
    for(int dy = -2; dy <= 2; dy++)
      for(int dx = -2; dx <= 2; dx++)
        _set(&q, size - 7 + dx, size - 7 + dy, MAX(abs(dx), abs(dy)) != 1);
  _format(&q, 0);   // reserves the modules; written again for the mask chosen

  // the bits run up and down in two-module columns, from the right, skipping the timing column
  int bit = 0;
  for(int right = size - 1; right >= 1; right -= 2)
  {
    if(right == 6) right = 5;
    for(int k = 0; k < size; k++)
      for(int j = 0; j < 2; j++)
      {
        const int x = right - j;
        const int y = ((right + 1) & 2) == 0 ? size - 1 - k : k;
        if(!q.fixed[y][x] && bit < total * 8)
        {
          q.dark[y][x] = (all[bit / 8] >> (7 - bit % 8)) & 1;
          bit++;
        }
      }
  }

  int best_score = -1;
  _qr_t out = q;
  for(int mask = 0; mask < 8; mask++)
  {
    _qr_t t = q;
    for(int y = 0; y < size; y++)
      for(int x = 0; x < size; x++)
        if(!t.fixed[y][x]) t.dark[y][x] ^= _masked(mask, x, y);
    _format(&t, mask);
    const int score = _penalty(&t);
    if(best_score < 0 || score < best_score)
    {
      best_score = score;
      out = t;
    }
  }

  JsonArray *rows = json_array_new();
  for(int y = 0; y < size; y++)
  {
    char line[QR_MAX + 1] = { 0 };
    for(int x = 0; x < size; x++) line[x] = out.dark[y][x] ? '1' : '0';
    json_array_add_string_element(rows, line);
  }
  return rows;
}
