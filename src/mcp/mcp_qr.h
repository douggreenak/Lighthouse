#pragma once

#include <json-glib/json-glib.h>

// `text` as a QR code (byte mode, error correction M, versions 1 to 6: up to 106 bytes): one string of '0' and '1'
// per row, '1' dark, without the quiet zone. NULL when the text is too long
JsonArray *mcp_qr_rows(const char *text);
