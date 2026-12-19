#!/usr/bin/env python3
"""Project-aware gallery adapter over the shared ComfyUI queue engine."""
import argparse
import json
import re
import random
import os
import sys
import urllib.parse
import uuid
from pathlib import Path
from types import SimpleNamespace

sys.dont_write_bytecode = True

import comfy_queue as core

HERE = Path(__file__).resolve().parent
PROMPT_TEMPLATES_FILE = HERE / 'prompt_templates.json'
PROMPT_DEFAULTS_FILE = HERE / 'prompt_defaults.json'


def _default_project():
	"""gravity if present, else the first discovered project."""
	for candidate in (HERE / 'gravity.json', HERE / 'projects' / 'gravity.json'):
		if core.is_project_file(candidate):
			return candidate
	found = core.discover_projects()
	if found:
		return found[0]
	return HERE / 'gravity.json'   # load_project() reports the real problem


cli = argparse.ArgumentParser(add_help=False)
cli.add_argument('--project', default=str(_default_project()))
selection, _ = cli.parse_known_args()
PROJECT_PATH = Path(selection.project).resolve()
CONFIG, BASE = core.load_project(PROJECT_PATH)
OUTPUT_DIR = (BASE / CONFIG.get('gallery_output', CONFIG['output'])).resolve()
STATE_PATH = OUTPUT_DIR / 'state.toml'


def use_project(path):
	"""Point the module at another project JSON and return its config.

	Every function below reads these globals when it is called, which is what
	lets an open gallery switch projects without a second process. The globals
	are assigned only after the file loads, so a bad project leaves the current
	one in place.
	"""
	global PROJECT_PATH, CONFIG, BASE, OUTPUT_DIR, STATE_PATH
	path = Path(path).resolve()
	config, base = core.load_project(path)
	for key in ('name', 'prompts', 'workflows', 'output'):
		config[key]              # a graph JSON has node ids for keys, not a project
	PROJECT_PATH = path
	CONFIG, BASE = config, base
	OUTPUT_DIR = (BASE / CONFIG.get('gallery_output', CONFIG['output'])).resolve()
	STATE_PATH = OUTPUT_DIR / 'state.toml'
	return CONFIG, BASE


DEFAULT_SERVER = core.DEFAULT_SERVER
DEFAULT_NEGATIVE = ''
http = core.request
get_history = core.history
nodes_of = core.nodes_of

def _mini_toml(text):
	line_re = re.compile(
		r'^\s*(?:\[(?P<section>[^\]]+)\]'
		r'|(?P<key>"(?:[^"\\]|\\.)*")\s*=\s*'
		r'(?P<val>true|false|-?\d+(?:\.\d+)?|"(?:[^"\\]|\\.)*")'
		r')\s*(?:#.*)?$'
	)
	state, section = {}, None
	for line in text.splitlines():
		m = line_re.match(line)
		if not m:
			continue
		if m.group("section"):
			section = state.setdefault(m.group("section"), {})
			continue
		if section is None:
			continue
		raw = m.group("val")
		if raw == "true":
			val = True
		elif raw == "false":
			val = False
		elif raw.startswith('"'):
			val = json.loads(raw)
		else:
			val = float(raw) if "." in raw else int(raw)
		section[json.loads(m.group("key"))] = val
	return state


PROJECTS_FILE = HERE / 'projects.json'   # the projects added by hand


def is_project_file(path):
	"""A project JSON names a project and its prompt, workflow and output
	paths; a ComfyUI graph has node ids for keys."""
	try:
		text = Path(path).read_text(encoding='utf-8')
	except OSError:
		return False
	if '"prompts"' not in text:	  # cheap veto before the parse
		return False
	try:
		config = json.loads(text)
	except ValueError:
		return False
	return isinstance(config, dict) and all(
		key in config for key in ('name', 'prompts', 'workflows', 'output'))


def discover_projects(added=()):
	"""Every project JSON in projects/ (and next to launch.py, for an old
	flat checkout), then the ones added by hand."""
	found = []
	for folder in (HERE / 'projects', HERE):
		if folder.is_dir():
			for path in sorted(folder.glob('*.json')):
				if path not in found and is_project_file(path):
					found.append(path)
	for path in added:
		path = Path(path)
		if path not in found and is_project_file(path):
			found.append(path)
	return found


def load_added_projects():
	try:
		text = PROJECTS_FILE.read_text(encoding='utf-8')
	except OSError:
		return []
	try:
		return [Path(entry) for entry in json.loads(text)]
	except ValueError:
		return []


def save_added_projects(paths):
	PROJECTS_FILE.write_text(
		json.dumps([str(path) for path in paths], indent='	') + '\n',
		encoding='utf-8')


def load_state(path=None):
	"""Read state.toml -> dict of sections. {} if missing or unreadable."""
	path = Path(path or STATE_PATH)   # read now: a project switch moves it
	if not path.exists():
		return {}
	text = path.read_text(encoding="utf-8")
	try:
		import tomllib
	except ImportError:
		return _mini_toml(text)
	try:
		return tomllib.loads(text)
	except Exception:
		return {}


def save_state(state, path=None):
	"""Write checkbox state as TOML (kept to the subset _mini_toml reads)."""
	path = Path(path or STATE_PATH)   # read now: a project switch moves it
	path.parent.mkdir(parents=True, exist_ok=True)
	lines = []
	for section in ("app", "prompts", "workflows", "jobs"):
		sec = state.get(section) or {}
		if not sec:
			continue
		lines.append(f"[{section}]")
		for key, val in sorted((str(k), v) for k, v in sec.items()):
			if isinstance(val, bool):
				shown = "true" if val else "false"
			elif isinstance(val, str):
				shown = json.dumps(val, ensure_ascii=False)
			elif isinstance(val, int):
				shown = str(val)
			elif isinstance(val, float):
				shown = repr(val)
				if "e" in shown or "E" in shown:
					shown = f"{val:.12f}".rstrip("0").rstrip(".")
			else:
				continue
			lines.append(f"{json.dumps(key, ensure_ascii=False)} = {shown}")
		lines.append("")
	path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def slg_slot(workflow):
	"""The ComfySwitchNode whose on_true feeds SkipLayerGuidanceDiTSimple.

	Returns (node_id, input_name) or (None, None).
	"""
	for nid, node in nodes_of(workflow, "ComfySwitchNode"):
		source = node["inputs"].get("on_true") or []
		target = workflow.get(str(source[0]) if source else "")
		if target and target.get("class_type") in (
			"SkipLayerGuidanceDiTSimple",
			"SkipLayerGuidance",
		):
			return nid, "switch"
	return None, None


def download_image(server, image_info, out_path):
	query = urllib.parse.urlencode(
		{
			"filename": image_info["filename"],
			"subfolder": image_info.get("subfolder", ""),
			"type": image_info.get("type", "output"),
		}
	)
	blob = http(f"{server}/view?{query}", timeout=120)
	out_path.parent.mkdir(parents=True, exist_ok=True)
	out_path.write_bytes(blob)



def find_workflows():
	return [Path(p) for p in core.discover_workflows(BASE / CONFIG['workflows']).values()]


def find_prompt_mds():
	"""Configured prompt packs, plus a nearby Music Tree pack when appropriate.

	The shipped Music Tree project intentionally keeps ``prompts`` empty so
	its checkout remains the source of truth. Make that same adjacent checkout
	visible to the desktop gallery as the CLI already does. A composer pack
	(``js/prompts.js``) is listed as its two per-model files, so Stable Audio
	and YuE2 prompts stay separate and each file can select its own proposed
	workflow; the gallery's Run batch reads the same list, so its saved
	prompt checkboxes keep matching the batch's job keys.
	"""
	paths = [BASE / p for p in CONFIG['prompts']]
	identity = f'{CONFIG.get("name", "")} {PROJECT_PATH.stem}'.casefold()
	if not paths and core.prompt_js.CHECKOUT in identity:
		pack = core.prompt_js.find_checkout(HERE)
		if pack is not None:
			siblings = core.prompt_js.sibling_packs(pack)
			paths.extend(siblings if siblings and core.prompt_js.is_composer(pack) else [pack])
	return paths


def attach_prompt_files(paths):
	"""Validate the combined project before writing links to the chosen packs."""
	current = find_prompt_mds()
	known = set(p.resolve() for p in current)
	added = []
	for path in map(Path, paths):
		path = path.resolve()
		if path in known:
			continue
		if path.suffix.lower() not in ('.md', '.json', '.js'):
			raise SystemExit(f'not a Markdown, JSON, or JavaScript prompt pack: {path}')
		if any(other.stem.casefold() == path.stem.casefold() for other in current + added):
			raise SystemExit(f'an attached prompt file already uses the name {path.stem!r}')
		known.add(path)
		added.append(path)
	if not added:
		return 0
	core.validate_item_ids([item for path in current + added for item in core.read_prompts(path)])
	all_paths = current + added
	config = dict(CONFIG, prompts=[os.path.relpath(path, BASE)
		if path.drive == BASE.drive else str(path) for path in all_paths])
	temporary = PROJECT_PATH.with_suffix('.json.tmp')
	temporary.write_text(json.dumps(config, ensure_ascii=False, indent='\t') + '\n', encoding='utf-8')
	temporary.replace(PROJECT_PATH)
	use_project(PROJECT_PATH)
	return len(added)



def prompt_templates(path=None):
	"""Read reusable model-specific prompt starters, separate from project packs."""
	path = Path(path or PROMPT_TEMPLATES_FILE)
	try:
		data = json.loads(path.read_text(encoding='utf-8'))
	except FileNotFoundError:
		return {}
	except (OSError, ValueError) as error:
		raise SystemExit(f'cannot read prompt templates {path}: {error}')
	rows = data.get('templates', data) if isinstance(data, dict) else {}
	if not isinstance(rows, dict):
		raise SystemExit(f'{path}: templates must be an object keyed by workflow stem')
	return {str(stem): (entry.get('text', '') if isinstance(entry, dict) else str(entry))
		for stem, entry in rows.items() if (entry.get('text') if isinstance(entry, dict) else entry)}


def prompt_defaults(path=None):
	"""Read optional workflow-specific fallback prompt text."""
	return core.prompt_defaults(path or PROMPT_DEFAULTS_FILE)


def _quoted(text):
	return '\n'.join('> ' + line if line else '>' for line in text.rstrip().splitlines())


def append_prompt(path, category, title, target, text, workflow=None, lyrics=None):
	"""Append one valid Markdown prompt card and return its parsed job key.

	`text` may be empty: that writes a draft card. `lyrics is not None` adds
	the Markdown song anchor, including when the lyrics are currently blank.
	"""
	path = Path(path)
	category, title, target, text = (str(value).strip() for value in (category, title, target, text))
	if not all((category, title, target)):
		raise SystemExit('category, title, and target are required')
	if workflow and not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*', workflow):
		raise SystemExit(f'invalid workflow stem {workflow!r}')
	if any(token in value for value in (category, title) for token in ('\n', '\r', '·', '→', '`')):
		raise SystemExit('category and title cannot contain Markdown heading delimiters')
	name = Path(target)
	if name.is_absolute() or '..' in name.parts or not name.suffix:
		raise SystemExit('target must be a relative filename with an extension')
	old = path.read_text(encoding='utf-8') if path.exists() else ''
	items = core.read_prompts(path) if any(
		_PROMPT_HEADING.match(line) for line in old.splitlines()) else []
	if any(item['target'] == target for item in items):
		raise SystemExit(f'a prompt already uses target {target!r}')
	lines = [f'### {len(items) + 1} · {category} · {title} → `{target}`']
	if workflow and text:
		lines.append(f'*For: {workflow}*')
	if text:
		lines.append(_quoted(text))
	if lyrics is not None:
		lines.extend(['*Lyrics:*', _quoted(lyrics)] if lyrics.strip() else ['*Lyrics:*'])
	lines.append('')   # the blank line that separates this card from the next
	path.parent.mkdir(parents=True, exist_ok=True)
	path.write_text(old.rstrip() + ('\n\n' if old.strip() else '') + '\n'.join(lines), encoding='utf-8')
	try:
		return parse_prompts(path)[-1]
	except BaseException:
		path.write_text(old, encoding='utf-8')
		raise


def draft_heading(path, stem='new'):
	"""(category, target) for a fresh card appended to `path`: the pack's
	last category, and a target no card in it uses yet."""
	items = core.read_prompts(path)
	used = {item['target'] for item in items}
	category = ((items[-1].get('heading') or {}).get('category') or 'art') if items else 'art'
	target, suffix = f'{stem}.png', 2
	while target in used:
		target, suffix = f'{stem}-{suffix}.png', suffix + 1
	return category, target


_PROMPT_HEADING = re.compile(r'^###\s+(\d+)\s*·\s*([^·]+)\s*·\s*(.+?)\s*→\s*`([^`]+)`\s*$')


def _prompt_spans(lines):
	starts = [i for i, line in enumerate(lines) if _PROMPT_HEADING.match(line.rstrip('\r\n'))]
	return [(start, starts[n + 1] if n + 1 < len(starts) else len(lines))
		for n, start in enumerate(starts)]


def _find_prompt(lines, target):
	"""The (start, end) line span of exactly one card with `target`."""
	matches = []
	for start, end in _prompt_spans(lines):
		match = _PROMPT_HEADING.match(lines[start].rstrip('\r\n'))
		if match and match.group(4) == target:
			matches.append((start, end))
	if len(matches) != 1:
		raise SystemExit(f'expected one prompt with target {target!r}, found {len(matches)}')
	return matches[0]


def _replace_span_text(lines, start, end, text, workflow=None):
	"""Rewrite the quoted text of one card inside `lines`, in place.

	`workflow=None` targets the fallback region, a stem targets that
	`*For: stem*` block. Clearing text the card never had is a no-op;
	giving a blocks-only card fallback text starts a region above the
	`*For:`/`*Style:`/`*ID:` lines.
	"""
	body = lines[start + 1:end]
	active = None
	lyrics_mode = False
	regions = []
	region_start = None
	region_scope = None
	for i, raw in enumerate(body):
		line = raw.strip()
		if line.startswith('*For:'):
			lyrics_mode = False
			if region_start is not None:
				regions.append((region_start, i, region_scope))
				region_start = None
			active = {name.strip() for name in line[5:].rstrip('*').split(',')}
			continue
		if line.startswith('*Lyrics:'):
			if region_start is not None:
				regions.append((region_start, i, region_scope))
				region_start = None
			active = None
			lyrics_mode = True
			continue
		if line.startswith('*Style:') or line.startswith('*Aspect:') or line.startswith('*ID:'):
			lyrics_mode = False
			if region_start is not None:
				regions.append((region_start, i, region_scope))
				region_start = None
			continue
		if line.startswith('>'):
			if not lyrics_mode and region_start is None:
				region_start, region_scope = i, active
		elif region_start is not None:
			regions.append((region_start, i, region_scope))
			region_start = None
		if not line.startswith('>'):
			lyrics_mode = False
	if region_start is not None:
		regions.append((region_start, len(body), region_scope))
	scope = workflow
	region = next((row for row in regions if
		(row[2] is None if scope is None else row[2] is not None and scope in row[2])), None)
	quoted = _quoted(text).splitlines()
	if region:
		a, b, _ = region
		ending = '\n' if body[b-1].endswith('\n') else ''
		body[a:b] = [line + ending for line in quoted]
	elif workflow:
		marker = next((i for i, line in enumerate(body)
			if line.strip().startswith('*For:') and workflow in {
				name.strip() for name in line.strip()[5:].rstrip('*').split(',')}), None)
		if marker is None:
			body.extend([f'*For: {workflow}*\n'] + [line + '\n' for line in quoted])
		else:
			body[marker + 1:marker + 1] = [line + '\n' for line in quoted]
	elif quoted:
		body[0:0] = [line + '\n' for line in quoted]
	lines[start + 1:end] = body


def _replace_span_lyrics(lines, start, end, lyrics):
	"""Replace the dedicated *Lyrics:* anchor block, creating it if needed."""
	body = lines[start + 1:end]
	marker = next((i for i, line in enumerate(body) if line.strip().startswith('*Lyrics:')), None)
	quoted = _quoted(lyrics).splitlines()
	if marker is None:
		if body and not body[-1].endswith(('\n', '\r')):
			body[-1] += '\n'
		body.extend(['*Lyrics:*\n'] + [line + '\n' for line in quoted])
	else:
		stop = marker + 1
		while stop < len(body) and (body[stop].strip().startswith('>') or not body[stop].strip()):
			stop += 1
		ending = '\n' if body[marker].endswith('\n') else ''
		body[marker + 1:stop] = [line + ending for line in quoted]
	lines[start + 1:end] = body


def replace_prompt_text(path, target, text, workflow=None):
	"""Replace the quoted text for a card (fallback or one named model block)."""
	path = Path(path)
	original = path.read_text(encoding='utf-8')
	lines = original.splitlines(keepends=True)
	start, end = _find_prompt(lines, target)
	_replace_span_text(lines, start, end, text, workflow)
	path.write_text(''.join(lines), encoding='utf-8')
	# Ensure the edited file remains parseable before reporting success.
	try:
		parse_prompts(path)
	except BaseException:
		path.write_text(original, encoding='utf-8')
		raise


def update_prompt(path, old_target, category=None, title=None, target=None,
		text=None, workflow=None, lyrics=None):
	"""Rewrite one card's heading and/or quoted text in a single write.

	The gallery's inline card editor saves through this: any combination
	of heading fields, one prompt block, and the dedicated lyrics block is
	written once, parse-checked, and rolled back on failure.
	"""
	path = Path(path)
	original = path.read_text(encoding='utf-8')
	lines = original.splitlines(keepends=True)
	start, end = _find_prompt(lines, old_target)
	match = _PROMPT_HEADING.match(lines[start].rstrip('\r\n'))
	if category is not None or title is not None or target is not None:
		new_category = match.group(2) if category is None else str(category).strip()
		new_title = match.group(3) if title is None else str(title).strip()
		new_target = old_target if target is None else str(target).strip()
		if not all((new_category, new_title, new_target)):
			raise SystemExit('category, title, and target are required')
		# only a changed field is validated: a heading the pack already
		# holds must stay saveable even if it is unusual
		if new_category != match.group(2) and any(
				token in new_category for token in ('\n', '\r', '·', '→', '`')):
			raise SystemExit('category cannot contain Markdown heading delimiters')
		if new_title != match.group(3) and any(
				token in new_title for token in ('\n', '\r', '·', '→', '`')):
			raise SystemExit('title cannot contain Markdown heading delimiters')
		name = Path(new_target)
		if ('\n' in new_target or '\r' in new_target or name.is_absolute()
				or '..' in name.parts or not name.suffix):
			raise SystemExit('target must be a relative filename with an extension')
		if new_target != old_target:
			other = [m.group(4) for s, _e in _prompt_spans(lines) if s != start
				for m in [_PROMPT_HEADING.match(lines[s].rstrip('\r\n'))] if m]
			if new_target in other:
				raise SystemExit(f'a prompt already uses target {new_target!r}')
		ending = '\r\n' if lines[start].endswith('\r\n') else '\n' if lines[start].endswith('\n') else ''
		lines[start] = f'### {match.group(1)} · {new_category} · {new_title} → `{new_target}`{ending}'
	if text is not None:
		_replace_span_text(lines, start, end, str(text).strip(), workflow)
	if lyrics is not None:
		current_target = target if target is not None else old_target
		start, end = _find_prompt(lines, current_target)
		_replace_span_lyrics(lines, start, end, str(lyrics).strip())
	path.write_text(''.join(lines), encoding='utf-8')
	try:
		parse_prompts(path)
	except BaseException:
		path.write_text(original, encoding='utf-8')
		raise


def reorder_prompt(path, target, delta):
	"""Move one whole prompt entry up/down within its Markdown file."""
	path = Path(path)
	lines = path.read_text(encoding='utf-8').splitlines(keepends=True)
	spans = _prompt_spans(lines)
	entries = []
	for start, end in spans:
		match = _PROMPT_HEADING.match(lines[start].rstrip('\r\n'))
		entries.append((match.group(4), start, end))
	index = next((i for i, row in enumerate(entries) if row[0] == target), None)
	if index is None:
		raise SystemExit(f'prompt target {target!r} not found')
	other = index + (-1 if delta < 0 else 1)
	if other < 0 or other >= len(entries):
		return False
	prefix = lines[:spans[0][0]] if spans else lines
	blocks = [lines[a:b] for a, b in spans]
	blocks[index], blocks[other] = blocks[other], blocks[index]
	for i, block in enumerate(blocks, 1):
		block[0] = re.sub(r'^(###\s+)\d+', rf'\g<1>{i}', block[0])
	path.write_text(''.join(prefix + [line for block in blocks for line in block]), encoding='utf-8')
	return True

def workflow_adapter(stem):
	if 'stable_audio' in stem:
		return 'stable-audio'
	if 'ace_music_flash' in stem:
		return 'ace-music-flash'
	if 'yue2' in stem:
		return 'yue2'
	return None


def enabled_for(job, workflow, state):
	# With no saved choice, every installed workflow participates in the
	# prompt × workflow batch. *For:* blocks are suggestions, not a filter.
	return state.get('workflows', {}).get(workflow.name, True)


def preferred_for(job):
	return core.preferred_workflows(job)


def proposed_for(job):
	"""Workflow stems suggested by this prompt, not enforced as a filter."""
	if job.get('workflow_prompts'):
		return tuple(job['workflow_prompts'])
	if job.get('model_prompts'):
		return tuple(job['model_prompts'])
	return tuple(core.preferred_workflows(job)) or (CONFIG.get('default_workflow'),)


def proposed_workflow_names(jobs, wf_paths):
	"""Installed workflow file names suggested by a group of prompts.

	The union of their suggestions, in the order the sidebar lists the
	workflows. A per-model music pack names one graph; a Markdown pack names
	every workflow its *For:* blocks mention.
	"""
	proposed = set()
	for job in jobs:
		proposed.update(proposed_for(job))
	return [path.name for path in wf_paths
		if path.stem in proposed or workflow_adapter(path.stem) in proposed]


def audio_owners(jobs):
	"""(adapter, type, sample_id) -> job key for collected audio renders.

	A music-pack job carries its own model block(s): a composed pack has both,
	a per-model file exactly one. A legacy cue has no block and may render
	through either supported audio graph, so it stays mapped to both.
	"""
	owners = {}
	for key, job in jobs.items():
		if job.get('media') != 'audio':
			continue
		adapters = tuple(job.get('model_prompts', {})) or ('stable-audio', 'yue2', 'ace-music-flash')
		for adapter in adapters:
			owners[(adapter, job['type'], job['sample_id'])] = key
	return owners


def caption_for(job, workflow):
	"""Resolve a prompt for any workflow without treating *For:* as a lock.

	Use an exact model/workflow block first, then the item's untagged text,
	then another authored block as generic text, and finally an optional
	workflow-specific default from prompt_defaults.json.
	"""
	text = None
	if job.get('model_prompts'):
		adapter = workflow_adapter(workflow)
		prompt = job['model_prompts'].get(adapter)
		if prompt:
			text = prompt.get('text') or prompt.get('style') or prompt.get('caption')
	if not text and workflow in job.get('workflow_prompts', {}):
		text = job['workflow_prompts'][workflow]
	if not text:
		fallback = job.get('fallback_texts', job.get('texts', [])) or []
		text = next((value for value in fallback if value and value.strip()), None)
	if not text:
		text = next((value for value in job.get('workflow_prompts', {}).values()
			if value and value.strip()), None)
	if not text and job.get('model_prompts'):
		for prompt in job['model_prompts'].values():
			text = prompt.get('text') or prompt.get('style') or prompt.get('caption')
			if text and text.strip():
				break
	if not text:
		text = prompt_defaults().get(workflow)
	if not text:
		text = job.get('caption')
	return text if text and text.strip() else None


def parse_prompts(path):
	jobs, audio_groups = [], {}
	for index, item in enumerate(core.project_items(core.read_prompts(path), CONFIG)):
		item.setdefault('aspect_ratio', '3:2')
		item.setdefault('megapixels', 1.5)
		for variant, text in enumerate(item['texts'][:1] if item.get('item_id') or item.get('workflow_prompts') else item['texts']):
			target = Path(item['target'])
			suffix = '' if variant == 0 else f'-{variant + 1}'
			slug = f'{Path(path).stem}__{target.parent.name}__{target.stem}{suffix}'
			if item.get('item_id'):
				slug = f"item__{item['item_id']}"
			job = dict(item, index=index + 1, category=item['situation'],
				slug=slug, filename=target.name, caption=text)
			if item.get('media') == 'audio' and not item.get('genre_id'):
				job.setdefault('sample_id', target.stem)
				job['source_target'] = item['target']
			if item.get('media') == 'audio' and item.get('genre_id'):
				model = item['adapter']
				prompt = {key: item[key] for key in ('text', 'style', 'caption', 'lyrics', 'seconds', 'duration', 'steps') if key in item}
				key = (item['genre_id'], item.get('type'), item['sample_id'])
				if key not in audio_groups:
					job['model_prompts'] = {model: prompt}
					audio_groups[key] = job
					jobs.append(job)
				else:
					audio_groups[key]['model_prompts'][model] = prompt
				continue
			jobs.append(job)
	for job in audio_groups.values():
		available = job['model_prompts']
		job['adapter'] = 'music-pack' if len(available) > 1 else next(iter(available))
		job['selected_adapter'] = 'stable-audio' if 'stable-audio' in available else next(iter(available))
		job.update(available[job['selected_adapter']])
		selected_prompt = available[job['selected_adapter']]
		job['caption'] = selected_prompt.get('text') or selected_prompt.get('style') or selected_prompt.get('caption') or ''
	return jobs


def job_state_key(path, job):
	if job.get('item_id'):
		return f"item::{job['item_id']}"
	return f"{Path(path).stem}::{job['slug']}"


# a gallery file: <slug>__s<seed>__<workflow>[_<n>].<ext>, plus the bare batch
# target <slug>.<ext>. A slug itself contains '__' (prompts__space__rock), so
# only the seed marker or a known workflow stem gives the cut.
SEEDED_NAME_RE = re.compile(r"^(?P<stem>.+?)__s(?P<seed>\d+)__")
SEED_RE = re.compile(r"__s(\d+)")


def split_name(name, stems):
	"""The prompt slug a rendered filename belongs to; `stems` are the workflow
	stems of the project, the only thing that separates a workflow suffix from
	the slug's own last segment."""
	base = Path(name).name.rsplit(".", 1)[0]
	seeded = SEEDED_NAME_RE.match(base)
	if seeded:
		return seeded.group("stem")
	for stem in sorted(stems, key=len, reverse=True):
		if base.endswith('__' + stem):
			return base[:-(len(stem) + 2)]
	return base


def seed_of(name):
	m = SEED_RE.search(Path(name).name)
	return int(m.group(1)) if m else None


def workflow_from_name(name, stems):
	"""The workflow stem a render was made with, or None.

	A gallery file names it: `<slug>__s<seed>__<workflow>[_<n>].<ext>`, and a
	bare batch target is `<slug>__<workflow>.<ext>`. Only a known stem of the
	project can be the workflow - a slug itself contains '__', the same reason
	split_name() needs the stems - so an unknown graph, a renamed file or a
	hand-made image reads as None.
	"""
	base = Path(name).name.rsplit(".", 1)[0]
	stems = sorted(stems, key=len, reverse=True)
	seeded = SEEDED_NAME_RE.match(base)
	if seeded:
		tail = base[seeded.end():]
		for stem in stems:
			if re.fullmatch(rf"{re.escape(stem)}(?:_\d+)?", tail):
				return stem
		return None
	return next((stem for stem in stems if base.endswith("__" + stem)), None)


def queue_plan(pairs, order="workflow"):
	"""The (prompt, workflow) pairs in the order they should be queued.

	ComfyUI loads a graph's models and keeps them while consecutive jobs use
	the same graph. With several workflows checked, a card-by-card queue swaps
	the workflow on every card and pays a reload each time; the default fills
	all of one workflow before the next starts, so each model set is loaded
	once per run. `prompt` keeps the old order - a card's workflows together -
	which is only cheaper when a single workflow is checked.
	"""
	pairs = list(pairs)
	if order != "workflow":
		return pairs
	rank = {}
	for _key, workflow in pairs:
		rank.setdefault(workflow, len(rank))
	return sorted(pairs, key=lambda pair: rank[pair[1]])  # stable: prompt order stays


def compatible(template, job):
	return core.compatible(template, job)


def patch_workflow(template, job, seed, args, workflow=None):
	settings = SimpleNamespace(steps=args.steps, cfg=args.cfg,
		negative=None if job.get('media') == 'audio' else args.negative or None, no_refine=True, size=None, aspect=None,
		megapixels=None, prefix=CONFIG.get('prefix', 'renders'), set=[],
		length=getattr(args, 'length', None))
	caption = caption_for(job, workflow)
	if caption is None:
		raise SystemExit(f'no caption for workflow {workflow}')
	job_data = dict(job, text=caption)
	if job.get('model_prompts'):
		adapter = core.music.adapter(template)
		model_prompt = job['model_prompts'].get(adapter)
		if model_prompt:
			job_data.update(model_prompt)
		job_data['text'] = caption
		job_data['adapter'] = adapter
	target = Path(job['filename'])
	if workflow and job.get('media') != 'audio':
		target = target.with_stem(f'{target.stem}__{workflow}')
	graph = core.patch_graph(template, dict(job_data,
		target=str(target), seed=seed, workflow=workflow, variant=0), settings)
	nid, name = slg_slot(graph)
	if nid is not None:
		graph[nid]['inputs'][name] = not args.no_slg
	return graph


def queue_job(server, graph, slug):
	settings = SimpleNamespace(no_extra_data=False, prefix=CONFIG.get('prefix', 'renders'))
	job = dict(target=slug, workflow=CONFIG['name'], situation='gallery')
	return core.queue_job(server, graph, str(uuid.uuid4()), core.job_extra_data(job, settings))


def main():
	parser = argparse.ArgumentParser(description='Batch the enabled gallery cards using the shared queue engine.')
	parser.add_argument('--project', default=str(PROJECT_PATH))
	parser.add_argument('--force', action='store_true')
	parser.add_argument('--list', action='store_true')
	parser.add_argument('--dry-run', action='store_true')
	parser.add_argument('--no-wait', action='store_true')
	options = parser.parse_args()
	state = load_state()
	app = state.get('app', {})
	server = app.get('server', DEFAULT_SERVER)
	core.manifest_path = OUTPUT_DIR / core.MANIFEST_NAME
	core.WORKFLOWS = core.discover_workflows(BASE / CONFIG['workflows'])
	parsed = {path: parse_prompts(path) for path in find_prompt_mds()}
	core.validate_item_ids(job for jobs in parsed.values() for job in jobs)
	queued = matched = 0
	for workflow in find_workflows():
		template = json.loads(workflow.read_text(encoding='utf-8'))
		nid, name = slg_slot(template)
		overrides = [] if nid is None else [f"{nid}.{name}={str(app.get('slg', True)).lower()}"]
		args = SimpleNamespace(steps=int(app['steps']) if app.get('steps') else None,
			cfg=float(app['cfg']) if app.get('cfg') else None,
			length=core.normalize_length(app.get('length')),
			negative=app.get('negative') or None, no_refine=True,
			size=None, aspect=None, megapixels=None, prefix=CONFIG.get('prefix', 'renders'),
			set=overrides, force=options.force, dry_run=options.dry_run,
			dump=None, no_extra_data=False)
		jobs = []
		for path, cards in parsed.items():
			if not state.get('prompts', {}).get(path.name, True):
				continue
			for job in cards:
				caption = caption_for(job, workflow.stem)
				if caption is None or not enabled_for(job, workflow, state) or not compatible(template, job) or not state.get('jobs', {}).get(job_state_key(path, job), True):
					continue
				# normalize the slug like gallery.py's stem_owner does, so
				# the batch filename maps back to the job when re-scanned
				target = OUTPUT_DIR / f"{job['slug'].replace(' ', '_')}__{workflow.stem}"
				if job.get('media') == 'audio':
					args.negative = None
					target = target.with_name(target.name + Path(job['filename']).suffix)
				jobs.append(dict(job, text=caption, target=str(target),
					seed=random.randrange(2**63), variant=0, workflow=workflow.stem))
		if options.list:
			core.print_table(jobs)
			continue
		if not jobs:
			continue
		matched += len(jobs)
		_, count = core.queue(server, jobs, args, str(uuid.uuid4()))
		queued += count
	if not matched and not options.list:
		print("Nothing queued: no enabled prompts match the selected workflows. Check the gallery checkboxes.")
	if queued and not options.no_wait and not options.dry_run:
		if not core.collect(server, core.load_manifest(), 1800):
			return 1
	return 0


if __name__ == '__main__':
	sys.exit(main())
