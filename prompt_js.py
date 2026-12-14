"""Load CommonJS prompt packs without leaving Python.

Music Tree's prompt files are data, not programs: `const` arrays of plain
objects plus an optional `module.exports`. A small recursive-descent parser
reads them directly — no Node runtime, no Python JavaScript packages.
Supported syntax: `const`/`let`/`var` declarations (optionally `export const`),
`module.exports = ...` / `export default ...`, single- and double-quoted and
backtick strings, numbers, booleans, null, comments, trailing commas, object
shorthand (`{ stableAudioPrompts }`) and references to earlier consts.

Runtime glue is skipped rather than rejected: a braceless `if (…)
module.exports = pack;`, object methods (`publish() { … }`) and calls on
already-bound data (`pack.publish(a, b)`). A composer file like
`js/prompts.js` builds its `list` inside such a call, so when the file itself
yields no rows the sibling per-model packs in `js/prompts/` are composed the
same way the runtime would: rows paired per `genre_id`/`sample_id`.

When the Music Tree checkout sits next to this generator under the same
parent directory, `find_checkout()` discovers its `js/prompts.js`, so
`--prompts music-tree` loads the pack with no configuration.
"""
import re
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent  # the generator checkout
CHECKOUT = 'music-tree'                 # sibling checkout directory name
PACK_PATH = Path('js') / 'prompts.js'   # composed pack inside a checkout
CATALOG = Path('js') / 'catalog.js'     # Music Tree marker for renamed checkouts
MODEL_PACKS = ('stable-audio', 'yue2', 'ace-music-flash')  # per-model exports beside the pack

IDENT = re.compile(r'[A-Za-z_$][\w$]*')
NUMBER = re.compile(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?')
HEX = '0123456789abcdefABCDEF'
ESCAPES = {'n': '\n', 't': '\t', 'r': '\r', 'b': '\b', 'f': '\f', 'v': '\v', '0': '\0'}


class _Source:
	"""Cursor over the JS text: skips comments and reports 1-based lines."""

	def __init__(self, text, name):
		self.text, self.name, self.pos = text, name, 0

	def fail(self, why):
		line = self.text.count('\n', 0, min(self.pos, len(self.text))) + 1
		raise SystemExit(f'{self.name}:{line}: {why}')

	def done(self):
		return self.pos >= len(self.text)

	def blank(self):
		"""Skip whitespace, // line comments and /* block comments */."""
		text, size = self.text, len(self.text)
		while self.pos < size:
			ch = text[self.pos]
			if ch in ' \t\r\n':
				self.pos += 1
			elif text.startswith('//', self.pos):
				end = text.find('\n', self.pos)
				self.pos = size if end < 0 else end + 1
			elif text.startswith('/*', self.pos):
				end = text.find('*/', self.pos + 2)
				if end < 0:
					self.fail('unterminated /* comment')
				self.pos = end + 2
			else:
				return

	def literal(self, word):
		"""Consume `word` when it is the next token (word tokens need a boundary)."""
		self.blank()
		if not self.text.startswith(word, self.pos):
			return False
		end = self.pos + len(word)
		if word[-1].isalnum() or word[-1] in '_$':
			tail = self.text[end:end + 1]
			if tail and (tail.isalnum() or tail in '_$'):
				return False
		self.pos = end
		return True

	def balanced(self, opening, closing):
		"""Consume a `(`/`[`/`{` group through its closing char and return its text.

		Quotes are skipped by the group counters, so a paren or brace inside a
		prompt string never ends a condition or an argument list early.
		"""
		self.blank()
		if not self.text.startswith(opening, self.pos):
			self.fail(f'expected {opening!r}')
		start = self.pos + 1
		depth, pos, text = 1, start, self.text
		while pos < len(text):
			ch = text[pos]
			if ch in '\'"`':
				pos = self.skip_string(pos)
				continue
			depth += (ch == opening) - (ch == closing)
			if not depth:
				self.pos = pos + 1
				return text[start:pos]
			pos += 1
		self.fail(f"unclosed {opening!r}")

	def skip_string(self, pos):
		"""`pos` is at an opening quote; return the index after its closing quote."""
		quote, pos = self.text[pos], pos + 1
		while pos < len(self.text):
			ch = self.text[pos]
			if ch == '\\':
				pos += 2
				continue
			if ch == quote:
				return pos + 1
			pos += 1
		self.pos, self.fail(f'unterminated {quote} string')

	def skip_statement(self):
		"""Drop one runtime statement - a call, an assignment - up to its `;`.

		Data declarations and exports are the pack; everything else in these
		files only fills objects at run time and has no static value.
		"""
		self.skip_until(';', asi=True)

	def skip_member(self):
		"""Drop one non-data object member - a method, an arrow - up to its `,`.

		A member cannot be scanned for a statement end: a method body holds its
		own `;` and braces, so the scan would run past the closing `}`.
		"""
		self.skip_until(',')

	def skip_until(self, stop, asi=False):
		"""Skip to `stop` at bracket depth 0, ignoring quotes and nested groups."""
		depth, pos, text = 0, self.pos, self.text
		while pos < len(text):
			ch = text[pos]
			if ch in '\'"`':
				pos = self.skip_string(pos)
				continue
			if ch in '([{':
				depth += 1
			elif ch in ')]}':
				if not depth:  # a close of the enclosing group: stop before it
					break
				depth -= 1
			elif not depth and ch == stop:
				pos += stop == ';'  # a statement's `;` is part of it
				break
			elif asi and not depth and ch == '\n' and self.ended_at(pos):
				break
			pos += 1
		self.pos = pos

	def ended_at(self, newline):
		"""True when the line break at `newline` ends a call-style statement."""
		text, end, depth = self.text, newline - 1, 0
		while end >= 0:
			ch = text[end]
			if ch in ')]}':
				depth += 1
			elif ch in '([{':
				if not depth:
					return False
				depth -= 1
			elif not depth and ch not in ' \t\r\n':
				return ch in ')}'
			end -= 1
		return False

	def expect(self, word):
		if not self.literal(word):
			self.fail(f'expected {word!r}')

	def word(self):
		self.blank()
		match = IDENT.match(self.text, self.pos)
		if not match:
			self.fail('unexpected end of file' if self.done()
				else f'unexpected {self.text[self.pos:self.pos + 1]!r}')
		self.pos = match.end()
		return match.group()

	def semicolon(self):
		self.blank()
		if self.text.startswith(';', self.pos):
			self.pos += 1

	# ------------------------------------------------------------ values

	def value(self, bindings):
		self.blank()
		if self.done():
			self.fail('unexpected end of file (missing value)')
		ch = self.text[self.pos]
		if ch == '{':
			return self.object(bindings)
		if ch == '[':
			return self.array(bindings)
		if ch in '\'"`':
			return self.string()
		if ch.isdigit() or ch in '+-.':
			return self.number()
		word = self.word()
		if word == 'true':
			return True
		if word == 'false':
			return False
		if word in ('null', 'undefined'):
			return None
		if word in bindings:
			return bindings[word]
		self.fail(f'unsupported value {word!r}; prompt packs hold plain data')

	def object(self, bindings):
		self.pos += 1  # {
		result = {}
		while True:
			self.blank()
			if self.done():
				self.fail("unclosed '{' object")
			if self.text.startswith('}', self.pos):
				self.pos += 1
				return result
			if self.text.startswith('...', self.pos):
				self.skip_member()  # spread: nothing static to read
				self.literal(',')
				continue
			ch = self.text[self.pos]
			if ch == '[':
				self.balanced('[', ']')  # computed key: not pack data
				key = None
			else:
				key = self.string() if ch in '\'"`' else self.word()
			self.blank()
			# anything after a key that is not data (a method, an arrow) is
			# runtime glue: skip it, keep the object's data keys
			if key is not None and self.text.startswith(':', self.pos):
				self.pos += 1
				self.blank()
				if self.text[self.pos:self.pos + 1] in ('(', '<'):
					self.skip_member()  # function data: not static
				else:
					result[key] = self.value(bindings)
			elif key is None:
				self.skip_member()      # computed key: no static name
			elif self.text.startswith('(', self.pos):
				self.balanced('(', ')')  # method signature
				self.blank()
				if self.text.startswith('{', self.pos):
					self.balanced('{', '}')  # ... and its body
				else:
					self.skip_member()
			elif self.text[self.pos:self.pos + 1] in ('}', ','):
				if key in bindings:
					result[key] = bindings[key]  # shorthand: { stableAudioPrompts }
				else:
					self.fail(f'unknown object key {key!r}; '
						'shorthand needs a matching const')
			else:
				self.skip_member()      # arrow shorthand or similar
			self.blank()
			if self.literal(','):
				continue
			self.expect('}')
			return result

	def array(self, bindings):
		self.pos += 1  # [
		result = []
		while True:
			self.blank()
			if self.done():
				self.fail("unclosed '[' array")
			if self.text.startswith(']', self.pos):
				self.pos += 1
				return result
			result.append(self.value(bindings))
			self.blank()
			if self.literal(','):
				continue
			self.expect(']')
			return result

	def string(self):
		quote = self.text[self.pos]
		self.pos += 1
		out = []
		while True:
			if self.done():
				self.fail(f'unterminated {quote} string')
			ch = self.text[self.pos]
			if ch == quote:
				self.pos += 1
				return ''.join(out)
			if ch == '\\':
				out.append(self.escape())
			elif quote == '`' and self.text.startswith('${', self.pos):
				self.fail('template ${...} interpolation is not '
					'supported; use plain quoted strings')
			else:
				out.append(ch)
				self.pos += 1

	def escape(self):
		self.pos += 1  # the backslash
		if self.done():
			self.fail('unterminated string escape')
		ch = self.text[self.pos]
		self.pos += 1
		if ch == 'u':
			if self.text.startswith('{', self.pos):
				end = self.text.find('}', self.pos)
				if end < 0:
					self.fail('unterminated \\u{...} escape')
				code, self.pos = self.text[self.pos + 1:end], end + 1
			else:
				code, self.pos = self.text[self.pos:self.pos + 4], self.pos + 4
			if len(code) < 4 or not all(c in HEX for c in code):
				self.fail(f'bad \\u escape \\u{code}')
			return chr(int(code, 16))
		if ch == 'x':
			code = self.text[self.pos:self.pos + 2]
			if len(code) < 2 or not all(c in HEX for c in code):
				self.fail(f'bad \\x escape \\x{code}')
			self.pos += 2
			return chr(int(code, 16))
		if ch in '\r\n':
			return ''  # line continuation
		return ESCAPES.get(ch, ch)

	def number(self):
		match = NUMBER.match(self.text, self.pos)
		if not match:
			self.fail('bad number')
		self.pos = match.end()
		text = match.group()
		return float(text) if any(c in text for c in '.eE') else int(text)

	# -------------------------------------------------------- statements

	def declare(self, bindings):
		for keyword in ('const', 'let', 'var'):
			if self.literal(keyword):
				break
		else:
			self.blank()
			if self.done():
				return
			self.skip_statement()  # a runtime call, not a data declaration
			return
		while True:
			name = self.word()
			self.expect('=')
			bindings[name] = self.value(bindings)
			if not self.literal(','):
				return self.semicolon()


def parse(text, name, initial_bindings=None):
	"""Parse top-level data declarations into (bindings, exports)."""
	source = _Source(text, name)
	bindings, exports = dict(initial_bindings or {}), None
	while True:
		source.blank()
		if source.done():
			return bindings, exports
		if source.literal('if'):
			# The guard's condition is runtime; its block holds the data (or a
			# braceless `module.exports = pack;` one-liner).
			source.balanced('(', ')')
			source.blank()
			if not source.text.startswith('{', source.pos):
				# `module.exports = pack;` on one line: the guard body is the rest
				inner_bindings, inner_exports = parse(source.text[source.pos:], name, bindings)
				bindings.update(inner_bindings)
				if inner_exports is not None:
					exports = inner_exports
				source.pos = len(source.text)
				continue
			body = source.balanced('{', '}')
			inner_bindings, inner_exports = parse(body, name, bindings)
			bindings.update(inner_bindings)
			if inner_exports is not None:
				exports = inner_exports
		elif source.literal('module'):
			source.expect('.')
			source.expect('exports')
			source.expect('=')
			exports = source.value(bindings)
			source.semicolon()
		elif source.literal('export'):
			if source.literal('default'):
				exports = source.value(bindings)
				source.semicolon()
			else:
				source.declare(bindings)
		else:
			source.declare(bindings)


def model_of(name):
	"""Map a prompt-array name to its model block ('stable'/'yue2'/'ace'), else None."""
	lowered = name.casefold()
	if 'stable' in lowered:
		return 'stable'
	if lowered.startswith('ace') or 'acemusic' in lowered:
		return 'ace'
	if 'yue' in lowered:
		return 'yue2'
	return None


def pair(lists, name):
	"""Fold model-specific arrays into composed rows keyed by genre/sample."""
	rows, index = [], {}
	for array_name, block_rows in lists:
		block = model_of(array_name)
		for position, row in enumerate(block_rows, 1):
			if not isinstance(row, dict):
				raise SystemExit(f'{name}: {array_name}[{position}] must be an object')
			key = (row.get('genre_id'), row.get('sample_id', 'main'))
			composed = index.get(key)
			if composed is None:
				composed = {'genre_id': key[0], 'sample_id': key[1]}
				index[key] = composed
				rows.append(composed)
			if block in composed:
				raise SystemExit(f'{name}: duplicate {block} prompt for {key[0]}/{key[1]}')
			composed[block] = row
	return {'list': rows}


def pack_of(bindings, exports, name):
	"""Pick the pack: an explicit export, else the declared prompt arrays."""
	source = exports if exports is not None else bindings
	if not isinstance(source, (dict, list)):
		raise SystemExit(f'{name}: expected const arrays or module.exports, '
			f'got {type(source).__name__}')
	if isinstance(source, list):
		return source
	if 'list' in source or 'samples' in source:
		return source
	lists = [(key, value) for key, value in source.items() if isinstance(value, list)]
	if not lists:
		raise SystemExit(f'{name}: no prompt arrays found; declare '
			'const prompts = [...] or set module.exports')
	if len(lists) == 1:
		return lists[0][1]
	modeled = [(key, value) for key, value in lists if model_of(key)]
	if not modeled:
		return source  # e.g. a Gravity cue pack: read_pack knows the shape
	if len(modeled) != len(lists):
		unmodeled = ', '.join(key for key, _ in lists if not model_of(key))
		raise SystemExit(f'{name}: cannot tell which model {unmodeled} holds; '
			'name arrays stable*/yue*/ace* or export one pack via module.exports')
	return pair(modeled, name)


def read(path):
	"""Parse a prompt pack file into Python data for music.read_pack.

	Anything rebuilt or skipped is reported on one console line, so a batch
	log shows why a composer pack did not read as plainly as it looked.
	"""
	path = Path(path)
	pack, notes = _pack(path)
	if notes:
		print(f'{path.name}: ' + '; '.join(notes))
	if not (pack.get('list') if isinstance(pack, dict) else pack):
		raise SystemExit(f'{path.name}: no prompts found; expected const arrays '
			'or module.exports holding prompt rows')
	return pack


def _pack(path):
	"""The pack plus a note for every runtime part that had to be skipped."""
	pack = _load(path)
	if isinstance(pack, list):
		return pack, []
	notes = []
	composer_rows = _composer_rows(path, pack, notes)
	if composer_rows is not None:
		return dict(pack, list=composer_rows), notes
	return pack, notes


def _load(path):
	"""The data a single file declares: its exported or declared prompt arrays."""
	try:
		text = path.read_text(encoding='utf-8-sig')
	except OSError as err:
		raise SystemExit(f'{path}: cannot read the prompt file ({err})')
	bindings, exports = parse(text, path.name)
	return pack_of(bindings, exports, path.name)


def _model_packs(directory):
	"""(file name, rows) for every per-model pack in a sibling `prompts/` dir."""
	found = []
	for sibling in sorted(directory.glob('*.js')):
		if model_of(sibling.stem) is None:
			continue
		rows = _load(sibling)
		if isinstance(rows, dict):
			rows = rows.get('list')
		if isinstance(rows, list) and rows:
			found.append((sibling.name, rows))
	return [(name, rows) for name, rows in found
		if isinstance(model_of(name), str)]


def _composer_rows(path, pack, notes):
	"""Rows for a composer file whose static `list` is filled at run time.

	A Music Tree style `js/prompts.js` publishes by calling into
	`js/prompts/stable-audio.js` and `js/prompts/yue2.js`. Pairing those two
	files per `genre_id`/`sample_id` is what `publish()` does, so the rows
	are the ones the page would show. None means "not a composer".
	"""
	if pack.get('list') or not isinstance(pack.get('models'), dict):
		return None
	packs = _model_packs(path.parent / 'prompts')
	if not packs:
		return None
	notes.append('composed ' + ' + '.join(
		f'{len(rows)} from prompts/{name}' for name, rows in packs)
		+ ': its own list is filled by publish() at run time')
	return pair(packs, path.name)['list']


# ------------------------------------------------------------- discovery

def find_checkout(root=None):
	"""The sibling Music Tree checkout's prompt pack, or None.

	The generator and the Music Tree checkout usually sit side by side in one
	parent directory; scanning that parent finds the pack with no setup. A
	renamed checkout still matches when it carries Music Tree's js/catalog.js.
	"""
	root = Path(root or HERE).resolve()
	for shared in dict.fromkeys((root.parent, root)):
		if not shared.is_dir():
			continue
		named = marked = None
		for child in sorted(shared.iterdir()):
			if not child.is_dir() or child.resolve() == root:
				continue
			pack = child / PACK_PATH
			if not pack.is_file():
				continue
			if child.name.casefold() == CHECKOUT:
				named = named or pack
			elif marked is None and (child / CATALOG).is_file():
				marked = pack
		if named or marked:
			return named or marked
	return None


def is_composer(path):
	"""True when a pack's own `list` is empty and filled at run time.

	Music Tree's ``js/prompts.js`` is the composer: its static ``list`` is
	empty and ``publish()`` fills it from the sibling per-model packs. A pack
	with a real list is data, not a composer, even when siblings exist.
	"""
	try:
		pack = _load(path)
		return _composer_rows(path, pack, []) is not None
	except SystemExit:
		return False


def sibling_packs(pack):
	"""Per-model prompt files beside a composer pack, in MODEL_PACKS order.

	Music Tree's ``js/prompts.js`` publishes by pairing
	``js/prompts/stable-audio.js`` and ``js/prompts/yue2.js``. A UI that lists
	the two model packs as separate prompt files asks for these siblings; a
	checkout without them returns an empty list, so the composed pack still
	stands in for itself.
	"""
	directory = Path(pack).resolve().parent / 'prompts'
	return [directory / f'{model}.js' for model in MODEL_PACKS
		if (directory / f'{model}.js').is_file()]


def publish_audio(source, root=None):
	"""Copy collected audio into a nearby Music Tree checkout and rebuild its index.

	Music Tree's own builder is authoritative for its asset layout: it copies
	takes into ``generated/<genre>/<model>/...`` and refreshes
	``generated/index.js``. Return a user-readable status; a missing checkout
	means there is nothing to publish, not an error.
	"""
	pack = find_checkout(root)
	if pack is None:
		return None
	checkout = pack.parent.parent
	builder = checkout / 'tools' / 'build-generated-index.cjs'
	if not builder.is_file():
		return False, f'Music Tree found at {checkout}, but tools/build-generated-index.cjs is missing'
	node = shutil.which('node')
	if not node:
		return False, 'Music Tree audio copy needs Node.js on PATH'
	try:
		result = subprocess.run([node, str(builder), '--src', str(Path(source).resolve())],
			cwd=checkout, capture_output=True, text=True, timeout=180, check=False)
	except (OSError, subprocess.TimeoutExpired) as error:
		return False, f'Could not publish audio to Music Tree: {error}'
	if result.returncode:
		detail = (result.stderr or result.stdout).strip()
		return False, f'Music Tree audio index failed: {detail or result.returncode}'
	return True, f'Copied Music Tree audio into {checkout / "generated"}: {result.stdout.strip()}'


def locate(source, base=None, root=None):
	"""Resolve a prompt-pack value to an existing file, or None.

	Accepts a real pack path, a directory holding js/prompts.js, or the
	sibling Music Tree checkout by name ('music-tree', optionally
	'music-tree/stable-audio', 'music-tree/yue2' or
	'music-tree/ace-music-flash' for its per-model exports).
	"""
	rel = Path(source).expanduser()
	candidates = [rel] if rel.is_absolute() else (
		[Path(base) / rel] if base is not None else []) + [rel]
	for path in (candidate.resolve() for candidate in candidates):
		if path.is_dir():
			pack = path / PACK_PATH
			return pack if pack.is_file() else None
		if path.is_file():
			return path
	if CHECKOUT not in rel.as_posix().casefold():
		return None
	checkout = find_checkout(root)
	if checkout is None:
		return None
	for model in MODEL_PACKS:
		if rel.as_posix().casefold().endswith(f'/{model}'):
			# the pack lives at <checkout>/js/prompts.js; per-model exports
			# sit beside it at <checkout>/js/prompts/<model>.js
			checkout_root = checkout.parent.parent
			per_model = checkout_root / 'js' / 'prompts' / f'{model}.js'
			return per_model if per_model.is_file() else checkout
	return checkout
