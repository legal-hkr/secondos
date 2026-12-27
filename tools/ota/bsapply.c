// SPDX-License-Identifier: GPL-3.0-or-later
// Core loop of bspatch (BSDIFF40 / BSDF2), called from ota_rebuild.py via ctypes.
// The control, diff and extra streams arrive already decompressed.

#include <stdint.h>
#include <string.h>

static int64_t offtin(const uint8_t *b)
{
	int64_t y = b[7] & 0x7f;
	for (int i = 6; i >= 0; i--)
		y = y * 256 + b[i];
	return (b[7] & 0x80) ? -y : y;
}

// Returns 0 on success, a negative value when the patch does not fit the buffers.
int bsapply(const uint8_t *old, int64_t old_size,
	    const uint8_t *ctrl, int64_t ctrl_len,
	    const uint8_t *diff, int64_t diff_len,
	    const uint8_t *extra, int64_t extra_len,
	    uint8_t *out, int64_t new_size)
{
	int64_t old_pos = 0, new_pos = 0, cp = 0, dp = 0, ep = 0;

	while (new_pos < new_size) {
		if (cp + 24 > ctrl_len)
			return -1;
		int64_t x = offtin(ctrl + cp);
		int64_t y = offtin(ctrl + cp + 8);
		int64_t z = offtin(ctrl + cp + 16);
		cp += 24;

		if (x < 0 || y < 0 || new_pos + x > new_size || dp + x > diff_len)
			return -2;
		for (int64_t i = 0; i < x; i++) {
			uint8_t d = diff[dp + i];
			int64_t o = old_pos + i;
			if (o >= 0 && o < old_size)
				d += old[o];
			out[new_pos + i] = d;
		}
		dp += x;
		new_pos += x;
		old_pos += x;

		if (new_pos + y > new_size || ep + y > extra_len)
			return -3;
		memcpy(out + new_pos, extra + ep, (size_t)y);
		ep += y;
		new_pos += y;
		old_pos += z;
	}
	return 0;
}
