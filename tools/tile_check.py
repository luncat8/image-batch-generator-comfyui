#!/usr/bin/env python3
"""Judge a texture the way the engine will: repeated, not alone.

A tile that looks fine on its own can seam, stripe or vignette once repeated.
This reads a PNG (stdlib only - zlib and struct, no Pillow), measures how
different the wrap edges are from the interior, and writes the two previews the
seamless-texture skill asks for:

    <stem>.3x3.png    the tile repeated three times each way
    <stem>.offset.png the classic offset check, seams moved to the middle

    python3 tools/tile_check.py output/textures/ground/grass-meadow.png
    python3 tools/tile_check.py output/textures-moss --recursive

The number to watch is the ratio: the mean colour step across the wrap edge
divided by the mean step between neighbouring pixels inside the tile. A seamless
tile sits near 1.0; consistent shadow or a hard join pushes one axis past ~1.4.
Perceptual smoothness is not measured - a soft tile can still stripe - so look
at the 3x3 preview too.
"""

import argparse
import struct
import sys
import zlib
from pathlib import Path

PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'
CHANNELS = {0: 1, 2: 3, 4: 2, 6: 4}   # grey, RGB, grey+alpha, RGBA


def read_png(path):
	"""-> (width, height, channels, rows of bytearrays), 8-bit non-interlaced."""
	data = Path(path).read_bytes()
	if not data.startswith(PNG_SIGNATURE):
		raise SystemExit(f'{path}: not a PNG')
	pos, header, idat = 8, None, bytearray()
	while pos + 8 <= len(data):
		length, kind = struct.unpack('>I4s', data[pos:pos + 8])
		chunk = data[pos + 8:pos + 8 + length]
		if kind == b'IHDR':
			header = struct.unpack('>IIBBBBB', chunk)
		elif kind == b'IDAT':
			idat += chunk
		elif kind == b'IEND':
			break
		pos += 12 + length
	if header is None:
		raise SystemExit(f'{path}: no IHDR')
	width, height, depth, colour, _, _, interlace = header
	if depth != 8 or interlace or colour not in CHANNELS:
		raise SystemExit(f'{path}: only 8-bit non-interlaced grey/RGB/RGBA PNGs are supported '
			f'(got depth={depth}, colour={colour}, interlace={interlace})')
	stride = width * CHANNELS[colour]
	raw = zlib.decompress(bytes(idat))
	rows, prior, pos = [], bytearray(stride), 0
	for _ in range(height):
		kind = raw[pos]
		line = bytearray(raw[pos + 1:pos + 1 + stride])
		pos += 1 + stride
		if kind == 1:      # Sub
			for i in range(CHANNELS[colour], stride):
				line[i] = (line[i] + line[i - CHANNELS[colour]]) & 0xFF
		elif kind == 2:    # Up
			line = bytearray((a + b) & 0xFF for a, b in zip(line, prior))
		elif kind == 3:    # Average
			step = CHANNELS[colour]
			for i in range(stride):
				left = line[i - step] if i >= step else 0
				line[i] = (line[i] + ((left + prior[i]) >> 1)) & 0xFF
		elif kind == 4:    # Paeth
			step = CHANNELS[colour]
			for i in range(stride):
				a = line[i - step] if i >= step else 0
				b, c = prior[i], (prior[i - step] if i >= step else 0)
				p = a + b - c
				pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
				pred = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
				line[i] = (line[i] + pred) & 0xFF
		elif kind != 0:
			raise SystemExit(f'{path}: unknown row filter {kind}')
		rows.append(line)
		prior = line
	return width, height, CHANNELS[colour], rows


def write_png(path, width, height, channels, rows):
	"""8-bit RGB(A) PNG with filter 0 rows."""
	colour = 6 if channels == 4 else 2
	stride = width * channels
	if len(rows) != height or any(len(row) != stride for row in rows):
		raise SystemExit(f'{path}: expected {height} rows of {stride} bytes')
	raw = b''.join(b'\x00' + bytes(row) for row in rows)

	def chunk(kind, payload):
		return (struct.pack('>I', len(payload)) + kind + payload +
			struct.pack('>I', zlib.crc32(kind + payload) & 0xFFFFFFFF))

	Path(path).write_bytes(PNG_SIGNATURE +
		chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, colour, 0, 0, 0)) +
		chunk(b'IDAT', zlib.compress(raw, 6)) + chunk(b'IEND', b''))


def mean_step(a, b):
	"""Mean absolute per-channel difference of two byte rows of equal length."""
	return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


def analyse(width, height, channels, rows):
	step = channels
	interior_x = sum(mean_step(rows[y][step:], rows[y][:-step]) for y in range(height)) / height
	interior_y = sum(mean_step(rows[y], rows[y - 1]) for y in range(1, height)) / (height - 1)
	# drop alpha from the wrap comparison: it is constant in these renders
	def rgb(row, index):
		return row[index * step:index * step + min(step, 3)]
	wrap_x = sum(mean_step(rgb(rows[y], 0), rgb(rows[y], width - 1)) for y in range(height)) / height
	wrap_y = sum(mean_step(rgb(rows[0], x), rgb(rows[height - 1], x)) for x in range(width)) / width
	return {
		'horizontal': (wrap_x, interior_x, wrap_x / interior_x if interior_x else 0.0),
		'vertical': (wrap_y, interior_y, wrap_y / interior_y if interior_y else 0.0),
	}


def previews(path, width, height, channels, rows):
	stem = Path(path).with_suffix('')
	tiled = [row * 3 for _ in range(3) for row in rows]
	write_png(stem.with_name(stem.name + '.3x3.png'), width * 3, height * 3, channels, tiled)
	half_y, half_x = height // 2, width // 2
	offset = [rows[y][half_x * channels:] + rows[y][:half_x * channels]
		for y in list(range(half_y, height)) + list(range(half_y))]
	write_png(stem.with_name(stem.name + '.offset.png'), width, height, channels, offset)
	return stem.with_name(stem.name + '.3x3.png'), stem.with_name(stem.name + '.offset.png')


def verdict(ratios):
	worst = max(ratios.values())
	if worst < 1.25:
		return 'seamless by the numbers'
	if worst < 1.6:
		return 'faint seam - check the 3x3 preview'
	return 'visible seam - regenerate through a tiling graph'


def check(path, quiet=False):
	width, height, channels, rows = read_png(path)
	stats = analyse(width, height, channels, rows)
	if not quiet:
		print(f'{path}  {width}x{height}')
		for axis, (wrap, inner, ratio) in stats.items():
			print(f'  {axis:11} wrap {wrap:6.2f}  interior {inner:5.2f}  ratio {ratio:4.2f}x')
		print(f'  -> {verdict({axis: s[2] for axis, s in stats.items()})}')
		tiled, offset = previews(path, width, height, channels, rows)
		print(f'  previews: {tiled}  {offset}')
	return stats


def main(argv=None):
	parser = argparse.ArgumentParser(
		description='Repeat a texture 3x3, measure its wrap seams, write previews.')
	parser.add_argument('paths', nargs='+', help='PNG files or directories')
	parser.add_argument('-r', '--recursive', action='store_true',
		help='walk directories for *.png (skipping our own previews)')
	parser.add_argument('-q', '--quiet', action='store_true', help='only the verdict lines')
	args = parser.parse_args(argv)

	files = []
	for raw in args.paths:
		path = Path(raw)
		if path.is_dir():
			pattern = '**/*.png' if args.recursive else '*.png'
			files += sorted(p for p in path.glob(pattern)
				if '.3x3.' not in p.name and '.offset.' not in p.name)
		else:
			files.append(path)
	if not files:
		raise SystemExit('no PNG files found')
	worst = 0.0
	for path in files:
		stats = check(path, quiet=args.quiet)
		if args.quiet:
			print(f'{path}: {verdict({axis: s[2] for axis, s in stats.items()})}')
		worst = max(worst, max(s[2] for s in stats.values()))
	return 0 if worst < 1.6 else 1


if __name__ == '__main__':
	sys.exit(main())
