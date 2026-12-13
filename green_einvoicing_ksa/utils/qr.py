"""ZATCA Phase 1 QR (TLV, Base64) and QR image helper."""
import base64
from io import BytesIO


def tlv(tag, value):
	data = str(value).encode("utf-8")
	if len(data) > 255:
		raise ValueError(f"QR field {tag} is longer than 255 bytes")
	return bytes([tag, len(data)]) + data


def phase1_qr(seller_name, vat_number, timestamp, total_with_vat, vat_amount):
	"""Tags: 1 seller, 2 VAT no, 3 ISO timestamp, 4 total incl. VAT, 5 VAT amount."""
	payload = b"".join(
		tlv(tag, value)
		for tag, value in enumerate(
			[seller_name, vat_number, timestamp, total_with_vat, vat_amount], start=1
		)
	)
	return base64.b64encode(payload).decode("ascii")


def decode_qr(b64):
	"""Debug helper: decode a TLV Base64 string into {tag: value}."""
	raw = base64.b64decode(b64)
	out, i = {}, 0
	while i < len(raw):
		tag, length = raw[i], raw[i + 1]
		out[tag] = raw[i + 2 : i + 2 + length].decode("utf-8", errors="replace")
		i += 2 + length
	return out


# ---------------------------------------------------------------------------------------------
# Small self-contained QR Code encoder (ISO 18004, byte mode, error correction L, versions 1-30).
# Written here because the QR libraries that ship with Frappe produce a symbol that the ZATCA app
# cannot read once the Phase 2 payload gets long (version 14 and up). Checked against OpenCV.
# ---------------------------------------------------------------------------------------------
# version: (EC codewords per block, blocks in group 1, data codewords in group 1, blocks in group 2, data codewords in group 2)
_ECC_L = {
	1: (7, 1, 19, 0, 0), 2: (10, 1, 34, 0, 0), 3: (15, 1, 55, 0, 0), 4: (20, 1, 80, 0, 0), 5: (26, 1, 108, 0, 0),
	6: (18, 2, 68, 0, 0), 7: (20, 2, 78, 0, 0), 8: (24, 2, 97, 0, 0), 9: (30, 2, 116, 0, 0), 10: (18, 2, 68, 2, 69),
	11: (20, 4, 81, 0, 0), 12: (24, 2, 92, 2, 93), 13: (26, 4, 107, 0, 0), 14: (30, 3, 115, 1, 116), 15: (22, 5, 87, 1, 88),
	16: (24, 5, 98, 1, 99), 17: (28, 1, 107, 5, 108), 18: (30, 5, 120, 1, 121), 19: (28, 3, 113, 4, 114), 20: (28, 3, 107, 5, 108),
	21: (28, 4, 116, 4, 117), 22: (28, 2, 111, 7, 112), 23: (30, 4, 121, 5, 122), 24: (30, 6, 117, 4, 118), 25: (26, 8, 106, 4, 107),
	26: (28, 10, 114, 2, 115), 27: (30, 8, 122, 4, 123), 28: (30, 3, 117, 10, 118), 29: (30, 7, 116, 7, 117), 30: (30, 5, 115, 10, 116),
}
_ALIGN = {
	2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34], 7: [6, 22, 38], 8: [6, 24, 42], 9: [6, 26, 46], 10: [6, 28, 50],
	11: [6, 30, 54], 12: [6, 32, 58], 13: [6, 34, 62], 14: [6, 26, 46, 66], 15: [6, 26, 48, 70], 16: [6, 26, 50, 74],
	17: [6, 30, 54, 78], 18: [6, 30, 56, 82], 19: [6, 30, 58, 86], 20: [6, 34, 62, 90], 21: [6, 28, 50, 72, 94],
	22: [6, 26, 50, 74, 98], 23: [6, 30, 54, 78, 102], 24: [6, 28, 54, 80, 106], 25: [6, 32, 58, 84, 110],
	26: [6, 30, 58, 86, 114], 27: [6, 34, 62, 90, 118], 28: [6, 26, 50, 74, 98, 122], 29: [6, 30, 54, 78, 102, 126],
	30: [6, 26, 52, 78, 104, 130],
}

_EXP, _LOG = [0] * 512, [0] * 256
_x = 1
for _i in range(255):
	_EXP[_i], _LOG[_x] = _x, _i
	_x <<= 1
	if _x & 0x100:
		_x ^= 0x11D
for _i in range(255, 512):
	_EXP[_i] = _EXP[_i - 255]


def _rs_generator(degree):
	poly = [1]
	for i in range(degree):
		nxt = [0] * (len(poly) + 1)
		for j, c in enumerate(poly):
			nxt[j] ^= c
			if c:
				nxt[j + 1] ^= _EXP[_LOG[c] + i]
		poly = nxt
	return poly  # highest degree first


def _rs_remainder(data, degree):
	gen = _rs_generator(degree)
	rem = [0] * degree
	for b in data:
		factor = b ^ rem[0]
		rem = rem[1:] + [0]
		if factor:
			lf = _LOG[factor]
			for i in range(degree):
				g = gen[i + 1]
				if g:
					rem[i] ^= _EXP[_LOG[g] + lf]
	return rem


def _bch(value, poly, bits_total, bits_data):
	rem = value << (bits_total - bits_data)
	top = poly.bit_length() - 1
	for i in range(bits_total - 1, top - 1, -1):
		if rem >> i & 1:
			rem ^= poly << (i - top)
	return (value << (bits_total - bits_data)) | rem


def _make_codewords(data, version):
	ec_len, n1, d1, n2, d2 = _ECC_L[version]
	capacity = n1 * d1 + n2 * d2
	bits = "0100" + format(len(data), "016b" if version >= 10 else "08b") + "".join(format(b, "08b") for b in data)
	if len(bits) > capacity * 8:
		return None
	bits += "0" * min(4, capacity * 8 - len(bits))
	bits += "0" * (-len(bits) % 8)
	words = [int(bits[i : i + 8], 2) for i in range(0, len(bits), 8)]
	pad = 0
	while len(words) < capacity:
		words.append((0xEC, 0x11)[pad])
		pad ^= 1
	blocks, pos = [], 0
	for size in [d1] * n1 + [d2] * n2:
		blocks.append(words[pos : pos + size])
		pos += size
	ecs = [_rs_remainder(b, ec_len) for b in blocks]
	out = []
	for i in range(max(d1, d2)):
		for b in blocks:
			if i < len(b):
				out.append(b[i])
	for i in range(ec_len):
		for e in ecs:
			out.append(e[i])
	return out


def _mask_fn(m):
	return (
		lambda r, c: (r + c) % 2 == 0,
		lambda r, c: r % 2 == 0,
		lambda r, c: c % 3 == 0,
		lambda r, c: (r + c) % 3 == 0,
		lambda r, c: (r // 2 + c // 3) % 2 == 0,
		lambda r, c: (r * c) % 2 + (r * c) % 3 == 0,
		lambda r, c: ((r * c) % 2 + (r * c) % 3) % 2 == 0,
		lambda r, c: ((r + c) % 2 + (r * c) % 3) % 2 == 0,
	)[m]


def _penalty(m, n):
	score = 0
	lines = [row for row in m] + [[m[r][c] for r in range(n)] for c in range(n)]
	for line in lines:
		run = 1
		for i in range(1, n):
			if line[i] == line[i - 1]:
				run += 1
			else:
				if run >= 5:
					score += run - 2
				run = 1
		if run >= 5:
			score += run - 2
		text = "".join("1" if v else "0" for v in line)
		score += 40 * (text.count("10111010000") + text.count("00001011101"))
	for r in range(n - 1):
		for c in range(n - 1):
			if m[r][c] == m[r][c + 1] == m[r + 1][c] == m[r + 1][c + 1]:
				score += 3
	dark = sum(map(sum, m))
	score += 10 * (abs(dark * 20 - n * n * 10) // (n * n))
	return score


def qr_matrix(data):
	"""Return the QR modules (list of rows of booleans) for bytes `data`, error correction L."""
	if isinstance(data, str):
		data = data.encode("utf-8")
	version, words = None, None
	for v in range(1, 31):
		words = _make_codewords(data, v)
		if words is not None:
			version = v
			break
	if version is None:
		raise ValueError("QR payload is too long")
	n = 17 + 4 * version
	mod = [[False] * n for _ in range(n)]
	fun = [[False] * n for _ in range(n)]

	def put(r, c, dark):
		mod[r][c] = bool(dark)
		fun[r][c] = True

	for i in range(n):
		put(6, i, i % 2 == 0)
		put(i, 6, i % 2 == 0)
	for r0, c0 in ((0, 0), (0, n - 7), (n - 7, 0)):
		for dr in range(-1, 8):
			for dc in range(-1, 8):
				r, c = r0 + dr, c0 + dc
				if 0 <= r < n and 0 <= c < n:
					d = max(abs(dr - 3), abs(dc - 3))
					put(r, c, d not in (2, 4) and d <= 3)
	pos = _ALIGN.get(version, [])
	for r0 in pos:
		for c0 in pos:
			if (r0 == 6 and c0 == 6) or (r0 == 6 and c0 == pos[-1]) or (r0 == pos[-1] and c0 == 6):
				continue
			for dr in range(-2, 3):
				for dc in range(-2, 3):
					put(r0 + dr, c0 + dc, max(abs(dr), abs(dc)) != 1)
	put(n - 8, 8, True)  # dark module
	for i in range(9):  # reserve format areas
		if not fun[8][i]:
			put(8, i, False)
		if not fun[i][8]:
			put(i, 8, False)
	for i in range(8):
		put(8, n - 1 - i, False)
		put(n - 1 - i, 8, False)
	put(n - 8, 8, True)
	if version >= 7:
		info = _bch(version, 0x1F25, 18, 6)
		for i in range(18):
			bit = info >> i & 1
			a, b = i // 3, i % 3 + n - 11
			put(a, b, bit)
			put(b, a, bit)

	# data placement
	bits = [b >> (7 - i) & 1 for b in words for i in range(8)]
	idx, c, up = 0, n - 1, True
	while c > 0:
		if c == 6:
			c -= 1
		rows = range(n - 1, -1, -1) if up else range(n)
		for r in rows:
			for cc in (c, c - 1):
				if not fun[r][cc]:
					mod[r][cc] = bool(bits[idx]) if idx < len(bits) else False
					idx += 1
		up = not up
		c -= 2

	def with_mask(mask):
		fn = _mask_fn(mask)
		m = [row[:] for row in mod]
		for r in range(n):
			for cc in range(n):
				if not fun[r][cc] and fn(r, cc):
					m[r][cc] = not m[r][cc]
		fmt = _bch(0b01 << 3 | mask, 0x537, 15, 5) ^ 0x5412  # 01 = error correction L
		bit = lambda i: fmt >> i & 1  # noqa: E731
		for i in range(6):
			m[i][8] = bool(bit(i))
		m[7][8], m[8][8], m[8][7] = bool(bit(6)), bool(bit(7)), bool(bit(8))
		for i in range(9, 15):
			m[8][14 - i] = bool(bit(i))
		for i in range(8):
			m[8][n - 1 - i] = bool(bit(i))
		for i in range(8, 15):
			m[n - 15 + i][8] = bool(bit(i))
		m[n - 8][8] = True
		return m

	return min((with_mask(k) for k in range(8)), key=lambda m: _penalty(m, n))


def qr_svg(text, scale=2, quiet=4):
	"""Crisp SVG (one path, whole pixels per module) of the QR. Image size = (modules + 2 x quiet) x scale pixels."""
	m = qr_matrix(text)
	n = len(m)
	size = n + 2 * quiet
	parts = []
	for r, row in enumerate(m):
		c = 0
		while c < n:
			if row[c]:
				start = c
				while c < n and row[c]:
					c += 1
				parts.append(f"M{start + quiet} {r + quiet}h{c - start}v1h-{c - start}z")
			else:
				c += 1
	px = size * scale
	return (
		f'<svg xmlns="http://www.w3.org/2000/svg" width="{px}" height="{px}" viewBox="0 0 {size} {size}" shape-rendering="crispEdges">'
		f'<rect width="{size}" height="{size}" fill="#fff"/><path fill="#000" d="{"".join(parts)}"/></svg>'
	)


def qr_data_uri(text, scale=None):
	"""data: URI (SVG) of the QR. `scale` = whole screen pixels per module (3 keeps it scannable from a normal monitor)."""
	if not text:
		return None
	svg = qr_svg(text, scale=scale or 3)
	return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("ascii")).decode("ascii")


def qr_print_uri(text, scale=10, quiet=2):
	"""High-resolution PNG data: URI for the printed invoice (solid black/white squares, no anti-aliased seams)."""
	if not text:
		return None
	import struct
	import zlib

	m = qr_matrix(text)
	n = len(m)
	size = (n + 2 * quiet) * scale
	rows = []
	for y in range(size):
		r = y // scale - quiet
		line = bytearray(b"\xff" * ((size + 7) // 8))
		if 0 <= r < n:
			for c in range(n):
				if m[r][c]:
					for x in range((c + quiet) * scale, (c + quiet + 1) * scale):
						line[x >> 3] &= ~(0x80 >> (x & 7)) & 0xFF
		rows.append(b"\x00" + bytes(line))

	def chunk(tag, data):
		body = tag + data
		return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

	png = (
		b"\x89PNG\r\n\x1a\n"
		+ chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 1, 0, 0, 0, 0))
		+ chunk(b"IDAT", zlib.compress(b"".join(rows), 9))
		+ chunk(b"IEND", b"")
	)
	return "data:image/png;base64," + base64.b64encode(png).decode("ascii")
