"""Audio prompt packs, model graph bindings, and output identity."""
import hashlib
import json
import re
from pathlib import Path

AUDIO_EXTS = ('.opus', '.flac', '.mp3', '.wav', '.ogg', '.m4a', '.aac')
LYRICS_SLOT = '##lyrics'  # placeholder value used by bundled lyrics-capable workflow nodes
SAVE_NODES = {'SaveAudio', 'SaveAudioMP3', 'SaveAudioOpus', 'SaveAudioAdvanced'}
GRAVITY_CUES = ('aim', 'armed', 'launch', 'fly')
SLUG = re.compile(r'[a-z0-9]+(?:[-_][a-z0-9]+)*')


def read_pack(path):
	label = '<prompt pack>' if isinstance(path, (dict, list)) else str(path)

	def invalid(message):
		raise SystemExit(f'{label}: {message}')

	if isinstance(path, (dict, list)):
		pack = path
	else:
		try:
			pack = json.loads(Path(path).read_text(encoding='utf-8'))
		except (OSError, ValueError) as err:
			invalid(str(err))
	if isinstance(pack, dict) and set(pack) == set(GRAVITY_CUES):
		return read_cues(pack, invalid)
	if isinstance(pack, dict) and 'list' in pack:
		rows = pack['list']
		if not isinstance(rows, list) or not rows:
			invalid('prompt file returned no list')
		return rows_from_entries(rows, invalid)
	if isinstance(pack, list):
		if not pack:
			invalid('expected a non-empty prompt array')
		if not all(isinstance(row, dict) for row in pack):
			invalid('prompt array entries must be objects')
			return []
		if all('stable' in row or 'yue2' in row or 'ace' in row for row in pack):
			return rows_from_entries(pack, invalid)  # composed rows, no list wrapper
		ace = any('caption' in row for row in pack)
		stable = not ace and any('text' in row or 'seconds' in row for row in pack)
		block = 'ace' if ace else 'stable' if stable else 'yue2'
		return rows_from_entries([
			{'genre_id': row.get('genre_id'), 'sample_id': row.get('sample_id', 'main'),
				block: row} for row in pack], invalid,
			default_adapter={'ace': 'ace-music-flash', 'stable': 'stable-audio',
				'yue2': 'yue2'}[block])
	rows = pack.get('samples') if isinstance(pack, dict) else None
	if not isinstance(rows, list) or not rows:
		invalid('expected a non-empty samples array')
	items = []
	seen = set()
	for i, row in enumerate(rows, 1):
		if not isinstance(row, dict):
			invalid(f'sample {i}: expected an object')
		genre, sample = row.get('genre_id'), row.get('sample_id')
		if not all(isinstance(v, str) and SLUG.fullmatch(v) for v in (genre, sample)):
			invalid(f'sample {i}: genre_id and sample_id must be lowercase slugs')
		if (genre, sample) in seen:
			invalid(f'duplicate sample {genre}/{sample}')
		seen.add((genre, sample))
		style, lyrics = row.get('style'), row.get('lyrics', '')
		if not isinstance(style, str) or not style.strip() or not isinstance(lyrics, str):
			invalid(f'sample {i}: style must be non-blank and lyrics must be text')
		items.append(dict(media='audio', adapter='yue2', type=genre, situation='music', genre_id=genre,
			sample_id=sample, target=f'{genre}/{sample}.opus', style=style,
			text=style, texts=[style], lyrics=lyrics, pack_index=i - 1))
	return items


def rows_from_entries(rows, invalid, default_adapter=None):
	"""Normalize Music Tree's composed rows or model-specific exports."""
	items, seen = [], set()
	for index, row in enumerate(rows):
		if not isinstance(row, dict):
			invalid(f'prompt {index + 1}: expected an object')
		genre, sample = row.get('genre_id'), row.get('sample_id', 'main')
		if not all(isinstance(v, str) and SLUG.fullmatch(v) for v in (genre, sample)):
			invalid(f'{genre}/{sample}: genre_id and sample_id must be lowercase slugs')
		blocks = ((('stable', 'stable-audio'), ('yue2', 'yue2'), ('ace', 'ace-music-flash'))
			if default_adapter is None else
			(('stable', 'stable-audio'),) if default_adapter == 'stable-audio' else
			(('ace', 'ace-music-flash'),) if default_adapter == 'ace-music-flash' else
			(('yue2', 'yue2'),))
		for block_name, adapter_name in blocks:
			block = row.get(block_name)
			if block is None:
				continue
			if not isinstance(block, dict):
				invalid(f'{genre}/{sample}: {block_name} prompt must be an object')
			key = (genre, sample, adapter_name)
			if key in seen:
				invalid(f'duplicate {adapter_name} prompt {genre}/{sample}')
			seen.add(key)
			common = dict(media='audio', adapter=adapter_name, type=genre,
				situation='music', genre_id=genre, sample_id=sample,
				pack_index=index)
			if adapter_name == 'stable-audio':
				text, seconds, steps = block.get('text'), block.get('seconds'), block.get('steps', 8)
				if not isinstance(text, str) or not text.strip():
					invalid(f'{genre}/{sample}: stable text must be non-blank')
				if type(seconds) not in (int, float) or not 0 < seconds <= 380:
					invalid(f'{genre}/{sample}: stable seconds must be 0 < s <= 380')
				if type(steps) is not int or steps < 1:
					invalid(f'{genre}/{sample}: stable steps must be a positive integer')
				items.append(dict(common, target=f'{genre}/{sample}.flac', text=text,
					texts=[text], style='', lyrics='', seconds=seconds, steps=steps))
			elif adapter_name == 'ace-music-flash':
				caption = block.get('caption', block.get('style', block.get('text')))
				lyrics = block.get('lyrics', '')
				duration = block.get('duration', block.get('seconds'))
				if not isinstance(caption, str) or not caption.strip() or not isinstance(lyrics, str):
					invalid(f'{genre}/{sample}: ace caption must be non-blank and lyrics must be text')
				if duration is not None and (type(duration) not in (int, float) or not 0 < duration <= 600):
					invalid(f'{genre}/{sample}: ace duration must be 0 < s <= 600')
				if len(caption) + len(lyrics) > 4096:
					invalid(f'{genre}/{sample}: ace caption and lyrics together exceed 4096 characters')
				item = dict(common, target=f'{genre}/{sample}.opus', style=caption,
					text=caption, texts=[caption], caption=caption, lyrics=lyrics)
				if duration is not None:
					item['duration'] = duration
				items.append(item)
			else:
				style, lyrics = block.get('style'), block.get('lyrics', '')
				if not isinstance(style, str) or not style.strip() or not isinstance(lyrics, str):
					invalid(f'{genre}/{sample}: style must be non-blank and lyrics must be text')
				items.append(dict(common, target=f'{genre}/{sample}.opus', style=style,
					text=style, texts=[style], lyrics=lyrics))
	if not items:
		invalid('no prompts for any model')
	return items


def read_cues(pack, invalid):
	items = []
	for cue in GRAVITY_CUES:
		rows = pack[cue]
		if not isinstance(rows, list):
			invalid(f'{cue}: expected a list of prompts')
		seen = set()
		for row in rows:
			if not isinstance(row, dict):
				invalid(f'{cue}: expected a prompt object')
			sample, text = row.get('id'), row.get('text')
			seconds, steps = row.get('seconds'), row.get('steps')
			if not isinstance(sample, str) or not SLUG.fullmatch(sample) or sample in seen:
				invalid(f'{cue}: expected unique lowercase prompt IDs')
			if not isinstance(text, str) or not text.strip():
				invalid(f'{cue}/{sample}: expected non-blank text')
			if type(seconds) not in (float, int) or not 0 < seconds < float('inf'):
				invalid(f'{cue}/{sample}: expected positive finite seconds')
			if type(steps) is not int or steps < 1:
				invalid(f'{cue}/{sample}: expected positive integer steps')
			seen.add(sample)
			items.append(dict(media='audio', adapter='stable-audio', type=cue, situation='sound',
				cue=cue, sample_id=sample, target=f'{cue}/{sample}.flac', style='', text=text,
				texts=[text], seconds=seconds, steps=steps, pack_index=len(items)))
	if not items:
		invalid('expected at least one cue prompt')
	return items


ACE_CLASSES = ('AceMusicFlashGenerateABC', 'TextEncodeAceMusicFlash',
	'EmptyAceMusicFlashLatentAudio')


def adapter(graph):
	if any(node.get('class_type') == 'YuE2GenerateMusic' for node in graph.values()):
		return 'yue2'
	if any(node.get('class_type') in ACE_CLASSES for node in graph.values()):
		return 'ace-music-flash'
	if any(node.get('class_type') == 'CLIPLoader' and node['inputs'].get('type') == 'stable_audio'
			for node in graph.values()):
		return 'stable-audio'
	return None


def supports(graph, item):
	# A Markdown song card must not silently lose its lyrics in Stable Audio,
	# which has no lyrics input. Instrumental/audio cue packs keep their
	# existing cross-model compatibility.
	if item.get('song') and adapter(graph) == 'stable-audio':
		return False
	# Audio prompts are reusable across the supported audio graphs. The graph
	# owns model-specific inputs not present in the prompt (lyrics, duration,
	# steps, etc.); its exported values remain the defaults.
	return adapter(graph) is not None


def stable_bindings(graph):
	samplers = [n['inputs'] for n in graph.values() if n.get('class_type') == 'KSampler']
	if len(samplers) != 1:
		raise SystemExit('Stable Audio workflow needs exactly one KSampler')
	sampler = samplers[0]

	def linked(inputs, name, class_type, key):
		link = inputs.get(name)
		node = graph.get(str(link[0]), {}) if isinstance(link, list) and len(link) == 2 else {}
		if node.get('class_type') != class_type or key not in node.get('inputs', {}):
			raise SystemExit(f'Stable Audio {name} must link to {class_type}.{key}')
		return node['inputs']

	positive = linked(sampler, 'positive', 'CLIPTextEncode', 'text')
	encoder = linked(positive, 'clip', 'CLIPLoader', 'clip_name')
	latent = linked(sampler, 'latent_image', 'EmptyLatentAudio', 'seconds')
	loader = linked(sampler, 'model', 'CheckpointLoaderSimple', 'ckpt_name')
	return positive, latent, sampler, loader, encoder


def patch_stable(graph, job, args):
	positive, latent, sampler, _, _ = stable_bindings(graph)
	positive['text'] = job['text']
	if job.get('seconds') is not None:
		latent['seconds'] = job['seconds']
	if job.get('steps') is not None:
		sampler['steps'] = job['steps']
	if args.steps is not None:
		sampler['steps'] = args.steps
	sampler['seed'] = job['seed']
	if args.cfg is not None:
		sampler['cfg'] = args.cfg


def save_nodes(graph):
	return [node for node in graph.values() if node.get('class_type') in SAVE_NODES]


def bindings(graph):
	"""Follow the generator's inputs, keeping shared ABC/sampler links intact.

	YuE2 and ACE Music Flash expose the same shape — a caption/style text
	node, a lyrics node, a shared SeedNode and the checkpoint's CLIP output —
	so both return (text, lyrics, seed, loader) input dicts; for ACE the
	text is the caption.
	"""
	generators = [n for n in graph.values()
		if n.get('class_type') in ('YuE2GenerateMusic', 'TextEncodeAceMusicFlash')]
	if len(generators) != 1:
		raise SystemExit('audio workflow needs exactly one YuE2GenerateMusic or '
			'TextEncodeAceMusicFlash node')
	generator = generators[0]
	primary = 'caption' if generator.get('class_type') == 'TextEncodeAceMusicFlash' else 'style'
	label = 'ACE Music Flash' if primary == 'caption' else 'YuE2'
	inputs = generator['inputs']

	def source(name, key):
		link = inputs.get(name)
		if not isinstance(link, list) or len(link) != 2:
			raise SystemExit(f'{label} {name} must link to a node with a {key} input')
		node = graph.get(str(link[0]), {}).get('inputs', {})
		if key not in node:
			raise SystemExit(f'{label} {name} source has no {key} input')
		return node

	return source(primary, 'value'), source('lyrics', 'value'), source('seed', 'seed'), source('clip', 'ckpt_name')


def duration_binding(graph):
	"""The inputs holding an ACE graph's maximum duration, or None if not ACE."""
	for node in graph.values():
		if node.get('class_type') != 'TextEncodeAceMusicFlash':
			continue
		link = node['inputs'].get('duration')
		if not isinstance(link, list) or len(link) != 2:
			raise SystemExit('ACE Music Flash duration must link to a node with a value input')
		source = graph.get(str(link[0]), {}).get('inputs', {})
		if 'value' not in source:
			raise SystemExit('ACE Music Flash duration source has no value input')
		return source
	return None


def provenance(graph, job):
	if adapter(graph) == 'stable-audio':
		positive, latent, sampler, loader, encoder = stable_bindings(graph)
		group = {'cue': job['cue']} if job.get('cue') else {'genre_id': job['genre_id']}
		return dict(group, sample_id=job['sample_id'], take=job['variant'] + 1,
			checkpoint=loader['ckpt_name'], encoder=encoder['clip_name'], text=positive['text'],
			seconds=latent['seconds'], **{key: sampler[key] for key in
				('seed', 'steps', 'cfg', 'sampler_name', 'scheduler')})
	style, lyrics, seed, loader = bindings(graph)
	# Keep the source pack identity so either model's take maps to the same card.
	group = ({'cue': job['cue']} if 'cue' in job else
		{'genre_id': job['genre_id']} if 'genre_id' in job else
		{'target': job.get('source_target', job.get('target', job['sample_id']))})
	record = dict(group, sample_id=job['sample_id'], take=job['variant'] + 1,
		checkpoint=loader['ckpt_name'], seed=seed['seed'],
		style=style['value'], lyrics=lyrics['value'])
	if adapter(graph) == 'ace-music-flash':
		# 'caption' names the ACE input accurately; 'style' stays as the
		# alias the shared audio readers (audition page, gallery) already use.
		record['caption'] = style['value']
		duration = duration_binding(graph)
		if duration is not None:
			record['duration'] = duration['value']
	return record


def cue_run_dir(graph, metadata):
	# Output naming is not a generation parameter.
	effective = {nid: (node['class_type'], {key: value for key, value in node['inputs'].items()
		if key != 'filename_prefix'}) for nid, node in graph.items()}
	digest = hashlib.sha256(json.dumps(effective, sort_keys=True).encode()).hexdigest()[:12]
	return f's{metadata["seed"]}-t{metadata["steps"]}--{digest}'


def model_dir(checkpoint):
	stem = Path(checkpoint.replace('\\', '/')).stem
	slug = re.sub(r'[^a-zA-Z0-9_-]+', '-', stem).strip('-') or 'checkpoint'
	digest = hashlib.sha256(checkpoint.encode()).hexdigest()[:10]
	return f'{slug[:80]}--{digest}'
