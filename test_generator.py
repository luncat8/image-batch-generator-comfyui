#!/usr/bin/env python3
"""Offline generator regressions: python -m unittest discover -s . -p 'test_*.py'."""
import contextlib
import io
import importlib.util
import json
import shutil
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.dont_write_bytecode = True

import comfy_queue as core
import launch
from tools.audio_audition import build as build_audition

HERE = Path(__file__).resolve().parent
GRAVITY_MD = HERE / 'projects' / 'gravity' / 'prompts.md'
JOKE_MD = HERE / 'projects' / 'gravity' / 'helper-joke-prompts.md'
ARC_MD = HERE / 'projects' / 'arc-steam' / 'prompts.md'
ARC_PROJECT = HERE / 'projects' / 'arc-steam.json'
GRAVITY_PROJECT = HERE / 'projects' / 'gravity.json'
STABLE_WF = HERE / 'workflows' / 'audio_stable_audio_3_medium_api.json'
AUDIO_WF = HERE / 'workflows' / 'audio_yue2_text2music_api.json'
ACE_WF = HERE / 'workflows' / 'audio_ace_music_flash_api.json'
VIDEO_WF = HERE / 'workflows' / 'video_minimax_pika_h3_flex_t2v_api.json'


def settings(**overrides):
	values = dict(steps=None, cfg=None, no_refine=True, negative=None,
		aspect=None, megapixels=None, size=None, prefix='test', set=[],
		variants=1, seed=42, out='/tmp/test-generator')
	values.update(overrides)
	return SimpleNamespace(**values)


class GeneratorTests(unittest.TestCase):
	def test_existing_prompts_and_variants(self):
		items = core.read_prompts(GRAVITY_MD)
		self.assertEqual(len(items), 18)
		self.assertEqual(len(items[-1]['texts']), 2)
		jobs = core.make_jobs(items, settings(), ['image_moss_image_t2i'])
		self.assertEqual(len(jobs), 19)
		self.assertTrue(jobs[-1]['target'].endswith('career/circus-2__image_moss_image_t2i.jpg'))

	def test_arc_pack_preserved(self):
		config, _ = core.load_project(ARC_PROJECT)
		self.assertEqual(len(config['prompts']), 1)
		pack = ARC_PROJECT.parent / config['prompts'][0]
		self.assertTrue(pack.is_file())
		self.assertEqual(len(core.read_prompts(pack)), 18)

	def test_kerot_pack_preserved(self):
		config, _ = core.load_project(HERE / 'projects' / 'kerot.json')
		pack = config and (HERE / 'projects' / config['prompts'][0])
		self.assertTrue(pack.is_file())
		self.assertEqual(len(core.read_prompts(pack)), 17)

	def test_all_templates_patch_without_mutating(self):
		for name, path in core.WORKFLOWS.items():
			with self.subTest(workflow=name):
				template = json.loads(Path(path).read_text())
				if core.workflow_media(template) == 'audio':
					continue  # exercised by the music binding test
				before = json.dumps(template)
				graph = core.patch_graph(template, dict(text='A silver launch rail.',
					seed=123, target='photos/career/test.jpg', situation='career'), settings())
				self.assertEqual(json.dumps(template), before)
				self.assertNotIn('##prompt', json.dumps(graph))
				video = bool(core.nodes_of(graph, 'SaveVideo'))
				seed_node = core.one_node(graph, 'RandomNoise' if video else 'KSampler')
				if 'seed' not in seed_node['inputs']:
					continue  # audio samplers take their seed elsewhere
				seed, _ = core.seed_slots(graph)[0]
				# a literal sampler seed, or the primitive a wired one reads
				self.assertEqual(seed['inputs']['noise_seed' if video else
					'seed' if seed is seed_node else core.SEED_PRIMITIVES[seed['class_type']]], 123)

	def test_image_and_video_prompts_cross_all_text_workflows(self):
		items = core.read_prompts(JOKE_MD)
		jobs = core.make_jobs(items, settings(), list(core.WORKFLOWS))
		text_graphs = [stem for stem, path in core.WORKFLOWS.items()
			if core.workflow_media(json.loads(Path(path).read_text())) in ('image', 'video')]
		self.assertEqual(len(jobs), len(items) * len(text_graphs))
		self.assertEqual({job['workflow'] for job in jobs}, set(text_graphs))
		self.assertTrue(any(job['situation'] == 'video' and 'image_' in job['workflow'] for job in jobs))
		self.assertTrue(any(job['situation'] != 'video' and 'video' in job['workflow'] for job in jobs))

	def test_extra_data_labels_queue_jobs_without_masking_prompt(self):
		job = dict(target='fabric/linen.png', workflow='image_moss_image_t2i',
			situation='fabric')
		data = core.job_extra_data(job, settings(no_extra_data=False))
		self.assertEqual(data, {'queue_manager': {
			'name': 'test · image_moss_image_t2i · fabric/linen',
			'workflow_id': 'image_moss_image_t2i-linen',
		}})
		self.assertNotIn('extra_pnginfo', data)
		json.dumps(data)
		self.assertIsNone(core.job_extra_data(job, settings(no_extra_data=True)))

	def test_seed_and_expander_slots_across_the_new_graphs(self):
		# SenseNova keeps the job seed in the `Int (Seed)` primitive both
		# samplers read; MiniMax hides its expander behind a JsonExtractString.
		sensenova = json.loads((HERE / 'workflows' / 'image_sensenova_u16_t2i.json').read_text())
		self.assertEqual(core.refine_slot(sensenova), ('60', 'value'))
		self.assertEqual([nid for nid, _ in core.nodes_of(sensenova, 'KSampler')], ['16', '67'])
		graph = core.patch_graph(sensenova, dict(text='A poster.', seed=7,
			target='art/poster.jpg', situation='art'), settings())
		self.assertEqual(graph['7']['inputs']['value'], 7)
		self.assertEqual(graph['16']['inputs']['seed'], ['15', 1])
		minimax = json.loads((HERE / 'workflows' / 'image_minimax_h3_image_t2i.json').read_text())
		self.assertEqual(core.refine_slot(minimax), ('23:22', 'switch'))
		graph = core.patch_graph(minimax, dict(text='A poster.', seed=7,
			target='art/poster.jpg', situation='art'), settings(no_refine=True))
		self.assertIs(graph['23:22']['inputs']['switch'], False)
		self.assertIs(graph['23:24']['inputs']['value'], 'A poster.')
		# a wired steps/cfg cannot be overridden on the sampler: say so instead
		with self.assertRaisesRegex(SystemExit, 'wires steps'):
			core.patch_graph(sensenova, dict(text='A poster.', seed=7,
				target='art/poster.jpg', situation='art'), settings(steps=12))

	def test_moss_shortcut_prefers_the_plain_graph(self):
		self.assertEqual(core.resolve_workflow('moss'), ['image_moss_image_t2i'])
		self.assertEqual(core.resolve_workflow('moss_image_base'),
			['image_moss_image_base_t2i'])
		# the seamless variant needs its custom nodes: never the shortcut target
		self.assertEqual(core.resolve_workflow('z_image'), ['image_z_image_turbo'])

	def test_negative_prompt_through_model_specific_encoders(self):
		# Qwen-Image 2.1 encodes prompt and negative prompt in one node, and
		# writes the image with SaveImageAdvanced.
		qwen = json.loads((HERE / 'workflows' / 'image_qwen_image_2_1_t2i.json').read_text())
		graph = core.patch_graph(qwen, dict(text='A poster.', seed=7,
			target='art/poster.jpg', situation='art'), settings(negative='blurry, watermark'))
		self.assertEqual(graph['459:452']['inputs']['negative_prompt'], 'blurry, watermark')
		self.assertEqual(graph['459:452']['inputs']['prompt'][0], '459:472')
		self.assertEqual(graph['461']['inputs']['filename_prefix'], 'test/art/poster')
		# a zeroed negative branch is not a text encoder: --negative stays a no-op
		krea = json.loads((HERE / 'workflows' / 'image_krea2_turbo_t2i_int8.json').read_text())
		self.assertEqual(core.negative_slot(krea), (None, None))

	def test_seamless_workflow_keeps_its_tiling_nodes(self):
		seamless = json.loads((HERE / 'workflows' / 'image_z_image_turbo_seamless_t2i.json').read_text())
		graph = core.patch_graph(seamless, dict(text='Seamless linen.', seed=9,
			target='fabric/linen.png', situation='fabric'), settings())
		self.assertEqual(graph['90']['class_type'], 'SeamlessTileModelDiT')
		self.assertEqual(graph['57:3']['inputs']['model'], ['90', 0])
		self.assertEqual(graph['57:8']['inputs']['vae'], ['91', 0])
		self.assertEqual(graph['57:27']['inputs']['text'], 'Seamless linen.')

	def test_moss_seamless_graphs_roll_and_keep_tile_control(self):
		# rolling + circular VAE, and the whole output still inside the graph
		seamless = json.loads((HERE / 'workflows' / 'image_moss_image_seamless_t2i.json').read_text())
		graph = core.patch_graph(seamless, dict(text='Seamless grass.', seed=5,
			target='ground/grass.png', situation='ground'), settings())
		self.assertEqual(graph['90']['class_type'], 'SeamlessTileModelDiT')
		self.assertEqual(graph['90']['inputs']['model'], ['57:28', 0])
		self.assertEqual(graph['91']['class_type'], 'MakeCircularVAEDiT')
		self.assertEqual(graph['57:8']['inputs']['vae'], ['91', 0])
		self.assertEqual(graph['57:3']['inputs']['seed'], 5)
		self.assertEqual(graph['57:3']['inputs']['steps'], 30)
		# the tile-control adapter: MOSS-LLLite V1 over the seamless draft, and
		# the second sampler starts from that draft re-encoded with the same VAE
		control = json.loads((HERE / 'workflows' / 'image_moss_image_tile_control_seamless.json').read_text())
		graph = core.patch_graph(control, dict(text='Seamless grass.', seed=5,
			target='ground/grass.png', situation='ground'), settings())
		self.assertEqual(graph['13']['class_type'], 'MossLLLiteApply')
		self.assertEqual(graph['13']['inputs']['control'], ['12', 0])
		self.assertEqual(graph['13']['inputs']['image'], ['11', 0])
		self.assertEqual(graph['14']['inputs'], {'pixels': ['11', 0], 'vae': ['10', 0]})
		self.assertEqual(graph['15']['inputs']['model'], ['13', 0])
		self.assertEqual(graph['15']['inputs']['latent_image'], ['14', 0])
		self.assertEqual([graph[n]['inputs']['seed'] for n in ('9', '15')], [5, 5])
		self.assertEqual(graph['10']['class_type'], 'MakeCircularVAEDiT')

	def test_size_and_raw_overrides(self):
		graph = core.build(VIDEO_WF,
			dict(text='A flag flutters.', seed=4, target='video/test.mp4', situation='video'),
			settings(size=(960, 640), set=['140:133.value=6']))
		self.assertEqual(graph['140:131']['inputs']['width'], 960)
		self.assertEqual(graph['140:131']['inputs']['height'], 640)
		self.assertEqual(graph['140:133']['inputs']['value'], 6)

	def test_global_length_binds_each_music_and_video_workflow(self):
		# 0 / blank inherit each graph's own length; >0 redefines the graph's
		# own control and nothing else (image graphs have none and ignore it)
		cases = [(STABLE_WF, 'audio_stable_audio_3_medium_api', ('11', 'seconds'), 4, 33),
			(ACE_WF, 'audio_ace_music_flash_api', ('4', 'value'), 120, 45),
			(AUDIO_WF, 'audio_yue2_text2music_api', ('33:25', 'max_duration'), 120, 75),
			(VIDEO_WF, 'video_minimax_pika_h3_flex_t2v_api', ('140:133', 'value'), 4, 12)]
		for path, stem, (node, key), default, wanted in cases:
			template = json.loads(path.read_text(encoding='utf-8'))
			before = json.dumps(template)
			graph = json.loads(before)
			if node == '11':
				found = core.length_binding(graph)[0]
				self.assertEqual(found['seconds'], default)
			else:
				found = graph[node]['inputs']
			self.assertEqual(found[key], default, stem)
			job = dict(text='A test cue.', seed=3, target=f'{stem}.out', situation='video',
				type='blues', cue='blues', genre_id='blues', sample_id='main', variant=0,
				media='audio' if path is not VIDEO_WF else 'video',
				item_id=None, workflow=stem)
			if path is VIDEO_WF:
				job.update(seed=3, target='video/test.mp4', situation='video')
			inherited = core.patch_graph(template, job, settings(length=None))
			self.assertEqual(json.dumps(template), before)
			if node == '11':
				self.assertEqual(core.length_binding(inherited)[0]['seconds'], default)
			else:
				self.assertEqual(inherited[node]['inputs'][key], default, stem)
			redefined = core.patch_graph(template, job, settings(length=wanted))
			if node == '11':
				self.assertEqual(core.length_binding(redefined)[0]['seconds'], wanted, stem)
			else:
				self.assertEqual(redefined[node]['inputs'][key], wanted, stem)
			self.assertEqual(json.dumps(template), before)

	def test_global_length_wins_over_pack_duration_and_keeps_int_inputs(self):
		template = json.loads(ACE_WF.read_text(encoding='utf-8'))
		pack = {'list': [{'genre_id': 'blues', 'sample_id': 'main',
			'ace': {'caption': 'Delta blues', 'duration': 180}}]}
		item, = core.music.read_pack(pack)
		job, = core.make_jobs([item], settings(seed=9, out='/tmp/len-test'), ['audio_ace_music_flash_api'])
		graph = core.patch_graph(template, job, settings(length=None))
		self.assertEqual(graph['4']['inputs']['value'], 180)   # pack duration stands when inheriting
		graph = core.patch_graph(template, job, settings(length=45))
		self.assertEqual(graph['4']['inputs']['value'], 45)    # global length redefines it
		self.assertEqual(core.music.provenance(graph, dict(job, variant=0))['duration'], 45)
		yue = json.loads(AUDIO_WF.read_text(encoding='utf-8'))
		yue_job = dict(job, adapter='yue2', media='audio', workflow='audio_yue2_text2music_api')
		graph = core.patch_graph(yue, yue_job, settings(length=45.4))
		self.assertEqual(graph['33:25']['inputs']['max_duration'], 45)   # INT input stays an int
		self.assertIsInstance(graph['33:25']['inputs']['max_duration'], int)

	def test_global_length_refuses_out_of_range_and_bad_values(self):
		video = json.loads(VIDEO_WF.read_text(encoding='utf-8'))
		job = dict(text='A flag.', seed=1, target='video/test.mp4', situation='video')
		with self.assertRaisesRegex(SystemExit, 'outside the video range'):
			core.patch_graph(video, job, settings(length=30))
		stable = json.loads(STABLE_WF.read_text(encoding='utf-8'))
		with self.assertRaisesRegex(SystemExit, 'outside the stable-audio range'):
			core.patch_graph(stable, dict(text='Cue.', seed=1, target='x.flac',
				situation='sound', media='audio', cue='fly', workflow='s'), settings(length=500))
		# image graphs have no length control and ignore the global value
		image = json.loads((HERE / 'workflows' / 'image_z_image_turbo.json').read_text(encoding='utf-8'))
		self.assertIsNone(core.length_binding(image))
		self.assertEqual(core.normalize_length(None), None)
		self.assertEqual(core.normalize_length(''), None)
		self.assertEqual(core.normalize_length(0), None)
		self.assertEqual(core.normalize_length('12.5'), 12.5)
		for bad in ('-3', 'abc', 'inf', 'nan'):
			with self.assertRaises(ValueError, msg=bad):
				core.normalize_length(bad)

	def test_unsupported_video_sampler_override(self):
		with self.assertRaisesRegex(SystemExit, 'ManualSigmas'):
			core.build(VIDEO_WF,
				dict(text='A flag.', seed=1), settings(steps=30))

	def test_unknown_aspect_ratio_names_the_valid_ones(self):
		template = json.loads(VIDEO_WF.read_text())
		with self.assertRaisesRegex(SystemExit, 'valid ratios'):
			core.patch_graph(template, dict(text='A flag.', seed=1,
				target='video/test.mp4', situation='video',
				aspect_ratio='7:3'), settings())

	def test_gallery_parser_and_compatibility(self):
		jobs = launch.parse_prompts(GRAVITY_MD)
		self.assertEqual(len(jobs), 19)
		for job in jobs:
			self.assertTrue(all(key in job for key in ('aspect_ratio', 'megapixels', 'caption', 'filename', 'slug', 'category')))
		self.assertEqual(len({j['slug'] for j in jobs}), 19)
		video = json.loads(VIDEO_WF.read_text())
		self.assertTrue(launch.compatible(video, jobs[0]))


	def test_gallery_filenames_map_to_their_prompt(self):
		stems = {path.stem for path in launch.find_workflows()}
		self.assertEqual(launch.split_name('prompts__space__rock.jpg', stems),
			'prompts__space__rock')
		for stem in stems:
			name = f'prompts__space__rock__s123__{stem}_2.png'
			self.assertEqual(launch.split_name(name, stems), 'prompts__space__rock')
		# a unknown suffix is not a workflow: keep the whole name as the stem
		self.assertEqual(launch.split_name('space__trench.jpg', stems), 'space__trench')
		self.assertEqual(launch.seed_of('prompts__space__rock__s123__image_moss_image_t2i.png'), 123)
		self.assertIsNone(launch.seed_of('prompts__space__rock.jpg'))

	def test_workflow_from_name_names_the_render(self):
		# the viewer reads the workflow out of the file name; a stem that is
		# not a graph of this project is not a workflow, and a bare batch
		# target names one too
		stems = {path.stem for path in launch.find_workflows()}
		self.assertEqual(launch.workflow_from_name(
			'prompts__space__rock__s123__image_moss_image_t2i.png', stems),
			'image_moss_image_t2i')
		self.assertEqual(launch.workflow_from_name(
			'prompts__space__rock__s123__image_moss_image_t2i_2.png', stems),
			'image_moss_image_t2i')
		self.assertEqual(launch.workflow_from_name(
			'prompts__space__rock__image_z_image_turbo.png', stems),
			'image_z_image_turbo')
		self.assertIsNone(launch.workflow_from_name('prompts__space__rock.jpg', stems))
		self.assertIsNone(launch.workflow_from_name(
			'prompts__space__rock__s123__unknown_graph.png', stems))

	def test_queue_plan_keeps_one_workflow_at_a_time(self):
		pairs = [('a', 'w1'), ('a', 'w2'), ('b', 'w1'), ('b', 'w3'),
			('c', 'w2'), ('c', 'w3')]
		# per workflow: every w1 job, then every w2 job, then w3; inside a
		# workflow the prompt order is kept (a stable sort, not a re-grouping)
		self.assertEqual(launch.queue_plan(pairs), [
			('a', 'w1'), ('b', 'w1'), ('a', 'w2'), ('c', 'w2'),
			('b', 'w3'), ('c', 'w3')])
		# the old card-by-card order stays available for one workflow runs
		self.assertEqual(launch.queue_plan(pairs, 'prompt'), pairs)
		self.assertEqual(launch.queue_plan([]), [])

	def test_nested_target_paths_and_pack_sizes(self):
		job = dict(target='assets/scenes/moon.jpg', variant=0)
		self.assertEqual(core.target_path(job, '/renders'), Path('/renders/assets/scenes/moon.jpg'))
		with self.assertRaises(SystemExit):
			core.target_path(dict(target='../escape.jpg', variant=0), '/renders')
		config, _ = core.load_project(ARC_PROJECT)
		items = core.project_items(core.read_prompts(ARC_MD), config)
		self.assertEqual(items[6]['aspect_ratio'], '16:9')
		self.assertEqual(items[6]['megapixels'], 1)

	def test_state_roundtrip(self):
		with tempfile.TemporaryDirectory() as directory:
			path = Path(directory) / 'nested/state.toml'
			state = {'app': {'server': 'http://host:8188', 'slg': False},
				'jobs': {'file::caption': False}}
			launch.save_state(state, path)
			self.assertEqual(launch.load_state(path), state)
			self.assertEqual(launch._mini_toml(path.read_text()), state)

	def test_project_discovery_skips_workflow_graphs(self):
		self.assertTrue(launch.is_project_file(GRAVITY_PROJECT))
		self.assertTrue(launch.is_project_file(ARC_PROJECT))
		found = launch.discover_projects()
		self.assertIn(GRAVITY_PROJECT, found)
		self.assertIn(ARC_PROJECT, found)
		self.assertNotIn(HERE / 'workflows' / 'image_moss_image_t2i.json', found)
		self.assertTrue(any(p.name == 'kerot.json' for p in found))

	def test_use_project_moves_output_state_and_workflows(self):
		before = (launch.PROJECT_PATH, launch.CONFIG, launch.BASE,
			launch.OUTPUT_DIR, launch.STATE_PATH)
		try:
			config, base = launch.use_project(ARC_PROJECT)
			self.assertEqual(config['name'], 'arc-steam')
			self.assertEqual(launch.PROJECT_PATH, ARC_PROJECT.resolve())
			self.assertEqual(launch.OUTPUT_DIR,
				(base / config['gallery_output']).resolve())
			self.assertEqual(launch.STATE_PATH, launch.OUTPUT_DIR / 'state.toml')
			self.assertEqual([p.name for p in launch.find_prompt_mds()],
				['prompts.md'])
			self.assertEqual(len(launch.parse_prompts(launch.find_prompt_mds()[0])), 18)
			# a broken project must leave the current one in place
			with self.assertRaises(SystemExit):
				launch.use_project(HERE / 'workflows' / 'image_moss_image_t2i.json')
			self.assertEqual(launch.CONFIG['name'], 'arc-steam')
		finally:
			launch.use_project(before[0])
		self.assertEqual(launch.CONFIG, before[1])
		self.assertEqual(launch.BASE, before[2])
		self.assertEqual(launch.OUTPUT_DIR, before[3])
		self.assertEqual(launch.STATE_PATH, before[4])

	def test_music_tree_project_shows_and_persists_adjacent_pack(self):
		with tempfile.TemporaryDirectory() as directory:
			root = Path(directory)
			project = root / 'music-tree.json'
			project.write_text(json.dumps(dict(name='music-tree', prompts=[],
				workflows='workflows', output='out')))
			pack = root / 'neighbor' / 'music-tree' / 'js' / 'prompts.js'
			pack.parent.mkdir(parents=True)
			pack.write_text("module.exports = {list: [{genre_id: 'blues', "
				"stable: {text: 'ambient', seconds: 30}, yue2: {style: 'ambient'}}]};",
				encoding='utf-8')
			extra = root / 'extra.md'
			extra.write_text('### 1 · art · Moon → `art/moon.jpg`\n> A moon\n',
				encoding='utf-8')
			previous = launch.PROJECT_PATH
			try:
				launch.use_project(project)
				with patch.object(core.prompt_js, 'find_checkout', return_value=pack):
					self.assertEqual(launch.find_prompt_mds(), [pack])
					self.assertEqual(launch.attach_prompt_files([extra]), 1)
				self.assertEqual(set(launch.CONFIG['prompts']),
					{str(Path('neighbor/music-tree/js/prompts.js')), 'extra.md'})
			finally:
				launch.use_project(previous)

	def test_music_tree_composer_lists_its_two_model_packs(self):
		"""A composer is listed as stable-audio.js and yue2.js, not as the
		merged prompts.js, so each file can select its own proposed workflow."""
		with tempfile.TemporaryDirectory() as directory:
			root = Path(directory)
			project = root / 'music-tree.json'
			project.write_text(json.dumps(dict(name='music-tree', prompts=[],
				workflows='workflows', output='out')))
			checkout = root / 'music-tree'
			(checkout / 'js' / 'prompts').mkdir(parents=True)
			composer = checkout / 'js' / 'prompts.js'
			composer.write_text("const generationPrompts = {models: {'stable-audio': {}, "
				"yue2: {}}, list: [], publish() { return this; }};\n"
				"if (typeof module !== 'undefined' && module.exports) "
				"module.exports = generationPrompts;\n", encoding='utf-8')
			(checkout / 'js' / 'prompts' / 'stable-audio.js').write_text(
				"const stableAudioPrompts = [{genre_id: 'blues', sample_id: 'main', "
				"seconds: 30, steps: 8, text: 'Blues'}];\n", encoding='utf-8')
			(checkout / 'js' / 'prompts' / 'yue2.js').write_text(
				"const yue2Prompts = [{genre_id: 'blues', sample_id: 'main', "
				"lyrics: '', style: 'Delta blues'}];\n", encoding='utf-8')
			previous = launch.PROJECT_PATH
			try:
				launch.use_project(project)
				with patch.object(core.prompt_js, 'find_checkout', return_value=composer):
					paths = launch.find_prompt_mds()
			finally:
				launch.use_project(previous)
			self.assertEqual([p.name for p in paths], ['stable-audio.js', 'yue2.js'])
			self.assertTrue(core.prompt_js.is_composer(composer))

	def test_static_pack_with_siblings_is_not_expanded(self):
		"""A pack with a real list is data, not a composer: siblings exist
		beside it, but the gallery lists the pack itself."""
		with tempfile.TemporaryDirectory() as directory:
			root = Path(directory)
			project = root / 'music-tree.json'
			project.write_text(json.dumps(dict(name='music-tree', prompts=[],
				workflows='workflows', output='out')))
			checkout = root / 'music-tree'
			(checkout / 'js' / 'prompts').mkdir(parents=True)
			pack = checkout / 'js' / 'prompts.js'
			pack.write_text("module.exports = {list: [{genre_id: 'blues', "
				"stable: {text: 'x', seconds: 30}, yue2: {style: 'y'}}]};",
				encoding='utf-8')
			(checkout / 'js' / 'prompts' / 'stable-audio.js').write_text(
				"const stableAudioPrompts = [{genre_id: 'blues', seconds: 30, text: 'x'}];",
				encoding='utf-8')
			(checkout / 'js' / 'prompts' / 'yue2.js').write_text(
				"const yue2Prompts = [{genre_id: 'blues', style: 'y'}];", encoding='utf-8')
			previous = launch.PROJECT_PATH
			try:
				launch.use_project(project)
				with patch.object(core.prompt_js, 'find_checkout', return_value=pack):
					paths = launch.find_prompt_mds()
			finally:
				launch.use_project(previous)
			self.assertEqual(paths, [pack])
			self.assertFalse(core.prompt_js.is_composer(pack))

	def test_music_tree_audio_publisher_uses_checkouts_index_builder(self):
		import prompt_js
		with tempfile.TemporaryDirectory() as directory:
			root = Path(directory)
			checkout = root / 'music-tree'
			builder = checkout / 'tools' / 'build-generated-index.cjs'
			builder.parent.mkdir(parents=True)
			builder.write_text('// fixture', encoding='utf-8')
			pack = checkout / 'js' / 'prompts.js'
			pack.parent.mkdir(parents=True)
			pack.touch()
			source = root / 'renders'
			with patch.object(prompt_js, 'find_checkout', return_value=pack), \
					patch.object(prompt_js.shutil, 'which', return_value='/node'), \
					patch.object(prompt_js.subprocess, 'run',
						return_value=SimpleNamespace(returncode=0, stdout='4 takes\\n', stderr='')) as run:
				ok, message = prompt_js.publish_audio(source)
			self.assertTrue(ok)
			self.assertIn(str(checkout / 'generated'), message)
			self.assertEqual(run.call_args.args[0],
				['/node', str(builder), '--src', str(source.resolve())])
			self.assertEqual(run.call_args.kwargs['cwd'], checkout)

	def test_default_project_prefers_gravity_else_first_discovered(self):
		found = core.discover_projects()
		self.assertTrue(found, 'projects/ must contain at least one project')
		# gravity wins when present, otherwise the first discovered project
		self.assertEqual(core.default_project(), GRAVITY_PROJECT)
		with tempfile.TemporaryDirectory() as directory:
			sub = Path(directory) / 'projects'
			sub.mkdir()
			project = sub / 'only.json'
			project.write_text(json.dumps(dict(name='only', prompts=['x.md'],
				workflows=str(HERE / 'workflows'), output='out')))
			core.PROJECTS_DIR = sub
			try:
				self.assertEqual(core.default_project(), project)
			finally:
				core.PROJECTS_DIR = HERE / 'projects'

	def test_external_project_and_workflow_directory(self):
		with tempfile.TemporaryDirectory() as directory:
			root = Path(directory)
			(root / 'pack.md').write_text('### 1 · art · hello → `photos/art/hello.jpg`\n> A moon.\n')
			(root / 'project.json').write_text(json.dumps(dict(name='external',
				prompts=['pack.md'], output='renders', workflows=str(HERE / 'workflows'))))
			with contextlib.redirect_stdout(io.StringIO()) as output:
				core.main(['--project', str(root / 'project.json'), '--list'])
			self.assertIn('hello.jpg', output.getvalue())

	def test_workflow_blocks_choose_text_and_preserve_item_identity(self):
		with tempfile.TemporaryDirectory() as directory:
			root = Path(directory)
			pack = root / 'original.md'
			moss, krea = 'image_moss_image_t2i', 'image_krea2_turbo_t2i_int8'
			pack.write_text('### 1 · art · Moon → `art/moon.jpg`\n*ID: moon-card*\n'
				f'> Fallback caption\n*For: {moss}*\n> {{\n>   "scene": "A moon"\n> }}\n'
				f'*For: {krea}*\n> moon, craters\n', encoding='utf-8')
			items = core.read_prompts(pack)
			self.assertEqual(core.texts_for(items[0], 'not-listed'), ['Fallback caption'])
			jobs = core.make_jobs(items, settings(out=directory), [moss, krea], auto_default='not-listed')
			self.assertEqual([j['text'] for j in jobs], ['{\n  "scene": "A moon"\n}', 'moon, craters'])
			self.assertNotEqual(jobs[0]['target'], jobs[1]['target'])
			card, = launch.parse_prompts(pack)
			self.assertTrue(launch.enabled_for(card, Path(moss + '.json'), {}))
			self.assertFalse(launch.enabled_for(card, Path(moss + '.json'), {'workflows': {moss + '.json': False}}))
			self.assertTrue(launch.enabled_for(card, Path('not-listed.json'), {}))
			self.assertEqual(launch.caption_for(card, krea), 'moon, craters')
			moved = pack.rename(root / 'moved.md')
			new, = launch.parse_prompts(moved)
			self.assertEqual(launch.job_state_key(pack, card), launch.job_state_key(moved, new))
			self.assertEqual(card['slug'], new['slug'])
			moved.write_text(f'### 1 · art · Moon → `art/moon.jpg`\n*For: {moss}*\n> Only Moss\n', encoding='utf-8')
			self.assertEqual(core.texts_for(core.read_prompts(moved)[0], krea), ['Only Moss'])

	def test_prompt_defaults_are_workflow_specific_fallbacks(self):
		with tempfile.TemporaryDirectory() as directory:
			path = Path(directory) / 'defaults.json'
			path.write_text(json.dumps({'version': 1, 'defaults': {'image_moss_image_t2i': 'generic fallback'}}))
			self.assertEqual(core.prompt_defaults(path), {'image_moss_image_t2i': 'generic fallback'})
			self.assertEqual(launch.prompt_defaults(path), {'image_moss_image_t2i': 'generic fallback'})
			with patch.object(launch, 'PROMPT_DEFAULTS_FILE', path):
				self.assertEqual(launch.caption_for({'caption': '', 'texts': [''], 'fallback_texts': [],
					'workflow_prompts': {}}, 'image_moss_image_t2i'), 'generic fallback')
			self.assertIsNone(launch.caption_for({'caption': '', 'texts': [''], 'fallback_texts': [],
				'workflow_prompts': {}}, 'missing-workflow'))
			with patch.object(core, 'PROMPT_DEFAULTS_FILE', path):
				self.assertEqual(core.texts_for({'texts': [''], 'fallback_texts': [],
					'workflow_prompts': {}}, 'image_moss_image_t2i'), ['generic fallback'])

	def test_workflow_preferences_are_suggestions_not_batch_filters(self):
		card = {'workflow_prompts': {'image_moss_image_t2i': 'specific'},
			'fallback_texts': [], 'texts': ['specific'], 'caption': 'specific'}
		self.assertEqual(launch.proposed_for(card), ('image_moss_image_t2i',))
		for name in ('image_moss_image_t2i', 'video_ltx', 'other'):
			self.assertTrue(launch.enabled_for(card, Path(name + '.json'), {}))
		self.assertFalse(launch.enabled_for(card, Path('video_ltx.json'),
			{'workflows': {'video_ltx.json': False}}))

	def test_proposed_workflow_names_unions_a_file(self):
		wfs = [Path('audio_stable_audio_3_medium_api.json'),
			Path('audio_yue2_text2music_api.json'), Path('audio_ace_music_flash_api.json'),
			Path('image_moss_image_t2i.json')]
		stable = {'adapter': 'stable-audio', 'media': 'audio'}
		yue = {'adapter': 'yue2', 'media': 'audio'}
		ace = {'adapter': 'ace-music-flash', 'media': 'audio'}
		self.assertEqual(launch.proposed_workflow_names([ace], wfs),
			['audio_ace_music_flash_api.json'])
		self.assertEqual(launch.proposed_workflow_names([stable], wfs),
			['audio_stable_audio_3_medium_api.json'])
		self.assertEqual(launch.proposed_workflow_names([stable, yue], wfs),
			['audio_stable_audio_3_medium_api.json', 'audio_yue2_text2music_api.json'])
		self.assertEqual(launch.proposed_workflow_names(
			[{'workflow_prompts': {'image_moss_image_t2i': 'x'}}], wfs),
			['image_moss_image_t2i.json'])

	def test_audio_owners_map_per_model_jobs_to_their_own_adapter(self):
		stable = {'media': 'audio', 'type': 'blues', 'sample_id': 'main',
			'model_prompts': {'stable-audio': {'text': 'x'}}}
		yue = {'media': 'audio', 'type': 'blues', 'sample_id': 'main',
			'model_prompts': {'yue2': {'style': 'y'}}}
		ace = {'media': 'audio', 'type': 'blues', 'sample_id': 'main',
			'model_prompts': {'ace-music-flash': {'caption': 'z'}}}
		cue = {'media': 'audio', 'type': 'launch', 'sample_id': 'impact',
			'adapter': 'stable-audio'}
		owners = launch.audio_owners({'s': stable, 'y': yue, 'a': ace, 'c': cue})
		self.assertEqual(owners[('stable-audio', 'blues', 'main')], 's')
		self.assertEqual(owners[('yue2', 'blues', 'main')], 'y')
		self.assertEqual(owners[('ace-music-flash', 'blues', 'main')], 'a')
		self.assertEqual(owners[('stable-audio', 'launch', 'impact')], 'c')
		self.assertEqual(owners[('yue2', 'launch', 'impact')], 'c')
		self.assertEqual(owners[('ace-music-flash', 'launch', 'impact')], 'c')

	def test_prompt_templates_append_edit_and_reorder(self):
		templates = launch.prompt_templates()
		self.assertIn('ideogram_4.6', templates)
		self.assertEqual(json.loads(templates['ideogram_4.6'])['subject'],
			'Describe the main subject and its defining features')
		with tempfile.TemporaryDirectory() as directory:
			pack = Path(directory) / 'prompts.md'
			pack.write_text('# Prompt pack\n\n'
				'### 1 · art · Moon → `moon.png`\n*Style: ink wash.*\n> A small moon.\n\n'
				'### 2 · art · Star → `star.png`\n> A bright star.\n')
			launch.replace_prompt_text(pack, 'moon.png', '{\\n  "scene": "A blue moon"\\n}')
			self.assertIn('"scene": "A blue moon"', launch.parse_prompts(pack)[0]['caption'])
			self.assertIn('*Style: ink wash.*', pack.read_text())
			self.assertTrue(launch.reorder_prompt(pack, 'star.png', -1))
			self.assertEqual([item['target'] for item in launch.parse_prompts(pack)],
				['star.png', 'moon.png'])
			created = launch.append_prompt(pack, 'art', 'Structured prompt', 'structured.png',
				templates['ideogram_4.6'], workflow='ideogram_4.6')
			self.assertEqual(created['workflow_prompts']['ideogram_4.6'], templates['ideogram_4.6'])
			launch.replace_prompt_text(pack, 'structured.png', '{\\n  "subject": "A red planet"\\n}',
				workflow='ideogram_4.6')
			self.assertIn('A red planet', launch.parse_prompts(pack)[-1]['workflow_prompts']['ideogram_4.6'])
			self.assertEqual([item['target'] for item in launch.parse_prompts(pack)],
				['star.png', 'moon.png', 'structured.png'])
			self.assertFalse(launch.reorder_prompt(pack, 'star.png', -1))
			empty = Path(directory) / 'empty.md'
			empty.write_text('# Empty pack\\n')
			self.assertEqual(launch.append_prompt(empty, 'art', 'First', 'first.png', 'A first prompt')['target'],
				'first.png')

	def test_draft_prompt_append_update_and_caption_guard(self):
		with tempfile.TemporaryDirectory() as directory:
			pack = Path(directory) / 'prompts.md'
			pack.write_text('# Pack\n\n'
				'### 1 · art · Moon → `moon.png`\n> A small moon.\n', encoding='utf-8')
			# an empty draft appends, parses, and never produces a caption
			created = launch.append_prompt(pack, 'art', 'New prompt', 'new.png', '')
			self.assertEqual(created['target'], 'new.png')
			self.assertEqual(created['texts'], [''])
			self.assertEqual(created['heading'], {'category': 'art', 'title': 'New prompt'})
			self.assertIsNone(launch.caption_for(created, None))
			# the batch engine skips the draft entirely
			items = core.read_prompts(pack)
			self.assertEqual(core.texts_for(items[1], 'missing-workflow'), [])
			# draft_heading reuses the pack's category and avoids its targets
			category, target = launch.draft_heading(pack)
			self.assertEqual(category, 'art')
			self.assertEqual(target, 'new-2.png')
			# one write updates heading fields and text together
			launch.update_prompt(pack, 'new.png', category='photo', title='Planet',
				target='planet.png', text='A red planet.')
			items = launch.parse_prompts(pack)
			self.assertEqual([item['target'] for item in items], ['moon.png', 'planet.png'])
			self.assertEqual(items[-1]['caption'], 'A red planet.')
			self.assertEqual(items[-1]['heading'], {'category': 'photo', 'title': 'Planet'})
			self.assertEqual(launch.caption_for(items[-1], None), 'A red planet.')
			# clearing the text turns it back into a draft
			launch.update_prompt(pack, 'planet.png', text='')
			self.assertEqual(launch.parse_prompts(pack)[-1]['caption'], '')
			self.assertIsNone(launch.caption_for(launch.parse_prompts(pack)[-1], None))
			# a target collision is refused and leaves the file alone
			with self.assertRaisesRegex(SystemExit, 'already uses target'):
				launch.update_prompt(pack, 'planet.png', target='moon.png')
			self.assertIn('`planet.png`', pack.read_text(encoding='utf-8'))
			# an empty model block never reaches the file
			with self.assertRaisesRegex(SystemExit, 'empty or repeated For block'):
				launch.update_prompt(pack, 'planet.png', text='',
					workflow='image_moss_image_t2i')

	def test_markdown_song_lyrics_anchor_round_trips_and_routes_to_vocal_models(self):
		with tempfile.TemporaryDirectory() as directory:
			pack = Path(directory) / 'songs.md'
			launch.append_prompt(pack, 'songs', 'New song', 'songs/new-song.opus', '', lyrics='')
			launch.update_prompt(pack, 'songs/new-song.opus',
				text='Indie folk ballad, intimate alto vocal, guitar and cello.',
				lyrics='[Verse 1]\nThe morning opens\n\n[Chorus]\nWe start again')
			card, = launch.parse_prompts(pack)
			self.assertEqual(card['media'], 'audio')
			self.assertTrue(card['song'])
			self.assertEqual(launch.proposed_for(card),
				('audio_yue2_text2music_api', 'audio_ace_music_flash_api'))
			self.assertEqual(card['lyrics'], '[Verse 1]\nThe morning opens\n\n[Chorus]\nWe start again')
			self.assertEqual(card['caption'], 'Indie folk ballad, intimate alto vocal, guitar and cello.')
			self.assertTrue(launch.compatible(json.loads(AUDIO_WF.read_text()), card))
			self.assertTrue(launch.compatible(json.loads(ACE_WF.read_text()), card))
			self.assertFalse(launch.compatible(json.loads(STABLE_WF.read_text()), card))
			self.assertIn('*Lyrics:*\n> [Verse 1]', pack.read_text(encoding='utf-8'))
			gui_graph = launch.patch_workflow(json.loads(AUDIO_WF.read_text()), card, 123,
				settings(no_slg=True), AUDIO_WF.stem)
			style, lyrics, *_ = core.music.bindings(gui_graph)
			self.assertEqual(style['value'], card['caption'])
			self.assertEqual(lyrics['value'], card['lyrics'])
			meta = core.music.provenance(gui_graph, dict(card, variant=0))
			self.assertEqual(meta['target'], 'songs/new-song.opus')
			previous_workflows = core.WORKFLOWS
			try:
				core.WORKFLOWS = {path.stem: str(path) for path in (AUDIO_WF, ACE_WF, STABLE_WF)}
				batch_jobs = core.make_jobs(core.read_prompts(pack), settings(out=directory),
					list(core.WORKFLOWS))
			finally:
				core.WORKFLOWS = previous_workflows
			self.assertEqual({item['workflow'] for item in batch_jobs},
				{AUDIO_WF.stem, ACE_WF.stem})
			self.assertTrue(all(item['lyrics'] == card['lyrics'] for item in batch_jobs))

	def test_validate_item_ids_accepts_markdown_songs_without_adapter(self):
		"""Regression: '+ song' crashed the gallery reload with
		KeyError 'adapter' - a Markdown song has no single adapter (it
		renders through either vocal workflow), so validation must not
		require one, while real music-pack duplicates still fail."""
		# the bundled template a fresh '+ song' project starts from
		core.validate_item_ids(core.read_prompts(HERE / 'templates' / 'song.md'))
		with tempfile.TemporaryDirectory() as directory:
			pack = Path(directory) / 'songs.md'
			launch.append_prompt(pack, 'songs', 'New song', 'songs/new.opus',
				'Indie folk ballad', lyrics='[Verse 1]\nThe morning opens')
			# the exact call the gallery makes on reload, across packs
			jobs = launch.parse_prompts(pack)
			core.validate_item_ids(jobs)
			image_pack = Path(directory) / 'art.md'
			image_pack.write_text('### 1 · art · Moon → `moon.png`\n> A moon.\n',
				encoding='utf-8')
			core.validate_item_ids(
				[*launch.parse_prompts(image_pack), *jobs])
			# a second song in the same pack (fresh stem) also validates
			launch.append_prompt(pack, 'songs', 'Second song', 'songs/second.opus',
				'', lyrics='')
			core.validate_item_ids(launch.parse_prompts(pack))
			# owners: a song maps to the vocal models only, never Stable
			owners = launch.audio_owners({'song': launch.parse_prompts(pack)[0]})
			sample = launch.parse_prompts(pack)[0]['sample_id']
			kind = launch.parse_prompts(pack)[0]['type']
			self.assertIn(('yue2', kind, sample), owners)
			self.assertIn(('ace-music-flash', kind, sample), owners)
			self.assertNotIn(('stable-audio', kind, sample), owners)
		# music-pack rows keep their duplicate identity check
		row = {'media': 'audio', 'adapter': 'yue2', 'type': 'blues',
			'sample_id': 'main', 'target': 'blues/main.opus'}
		with self.assertRaisesRegex(SystemExit, 'duplicate audio sample'):
			core.validate_item_ids([dict(row), dict(row)])
		# an adapter-less row still dedupes on type + sample
		song = {'media': 'audio', 'type': 'New song', 'sample_id': 'new',
			'target': 'new.opus'}
		core.validate_item_ids([dict(song)])
		with self.assertRaisesRegex(SystemExit, 'duplicate audio sample'):
			core.validate_item_ids([dict(song), dict(song)])

	def test_prompt_templates_cover_every_bundled_workflow(self):
		templates = launch.prompt_templates()
		stems = sorted(path.stem for path in (HERE / 'workflows').glob('*.json'))
		self.assertGreaterEqual(len(stems), 10)
		for stem in stems:
			self.assertIn(stem, templates, f'no prompt template for {stem}')
			self.assertTrue(templates[stem].strip(), f'empty prompt template for {stem}')
		# the external starter is kept alongside the bundled ones
		self.assertIn('ideogram_4.6', templates)

	def test_prompt_pack_template_is_created_and_attached(self):
		with tempfile.TemporaryDirectory() as directory:
			root = Path(directory)
			project = root / 'project.json'
			project.write_text(json.dumps(dict(name='test', prompts=[],
				workflows='workflows', output='out')))
			previous = launch.PROJECT_PATH
			try:
				launch.use_project(project)
				self.assertEqual(launch.existing_prompt_files(), [])
				pack, target = launch.create_prompt_pack()
				self.assertTrue(pack.is_file())
				self.assertEqual(pack.name, 'prompts.md')
				self.assertEqual([p.name for p in launch.existing_prompt_files()],
					['prompts.md'])
				self.assertEqual(json.loads(project.read_text())['prompts'],
					['prompts.md'])
				card, = launch.parse_prompts(pack)
				self.assertEqual(card['target'], target)
				self.assertEqual(card['texts'], [''])   # a draft: it never queues
				self.assertIsNone(launch.caption_for(card, None))
				# a second pack gets its own name instead of clobbering the
				# first; targets only need to be unique within one pack
				other, other_target = launch.create_prompt_pack()
				self.assertNotEqual(other, pack)
				other_card, = launch.parse_prompts(other)
				self.assertEqual(other_card['target'], other_target)
				self.assertEqual(json.loads(project.read_text())['prompts'],
					['prompts.md', 'prompts-2.md'])
			finally:
				launch.use_project(previous)

	def test_create_prompt_pack_recreates_a_deleted_listed_pack(self):
		with tempfile.TemporaryDirectory() as directory:
			root = Path(directory)
			project = root / 'project.json'
			project.write_text(json.dumps(dict(name='test', prompts=['gone.md'],
				workflows='workflows', output='out')))
			previous = launch.PROJECT_PATH
			try:
				launch.use_project(project)
				# a listed-but-missing pack is skipped, not fatal
				self.assertEqual(launch.existing_prompt_files(), [])
				before = project.read_text()
				pack, target = launch.create_prompt_pack()
				self.assertEqual(pack, root / 'gone.md')   # where the project points
				self.assertEqual(project.read_text(), before)   # config stays true
				card, = launch.parse_prompts(pack)
				self.assertEqual(card['target'], target)
				# the recreated pack accepts a normal append after the example card
				launch.append_prompt(pack, 'drafts', 'Moon', 'moon.png', 'A bright moon.')
				self.assertEqual([item['target'] for item in launch.parse_prompts(pack)],
					[target, 'moon.png'])
			finally:
				launch.use_project(previous)

	def test_song_pack_template_marks_the_card_as_a_song(self):
		with tempfile.TemporaryDirectory() as directory:
			root = Path(directory)
			project = root / 'project.json'
			project.write_text(json.dumps(dict(name='test', prompts=[],
				workflows='workflows', output='out')))
			previous = launch.PROJECT_PATH
			try:
				launch.use_project(project)
				pack, target = launch.create_prompt_pack(kind='song')
				card, = launch.parse_prompts(pack)
				self.assertTrue(card['song'])
				self.assertEqual(card['media'], 'audio')
				self.assertEqual(card['target'], target)
				self.assertEqual(card['lyrics'], '')
				self.assertEqual(launch.proposed_for(card),
					('audio_yue2_text2music_api', 'audio_ace_music_flash_api'))
				# the editor's save path: music prompt and lyrics land in the card
				launch.update_prompt(pack, target,
					text='Indie folk ballad, intimate alto vocal, guitar.',
					lyrics=launch.lyrics_update(card, '[Chorus]\nWe start again'))
				card, = launch.parse_prompts(pack)
				self.assertEqual(card['caption'],
					'Indie folk ballad, intimate alto vocal, guitar.')
				self.assertEqual(card['lyrics'], '[Chorus]\nWe start again')
				# an emptied field on a song keeps the anchor, so it stays a song
				launch.update_prompt(pack, target, lyrics=launch.lyrics_update(card, ''))
				card, = launch.parse_prompts(pack)
				self.assertTrue(card['song'])
				self.assertEqual(card['lyrics'], '')
			finally:
				launch.use_project(previous)

	def test_lyrics_update_never_anchors_an_instrumental_card(self):
		self.assertIsNone(launch.lyrics_update({}, None))
		self.assertIsNone(launch.lyrics_update({}, ''))
		self.assertIsNone(launch.lyrics_update({'song': True}, None))
		self.assertEqual(launch.lyrics_update({'song': True}, ''), '')
		self.assertEqual(launch.lyrics_update({}, '  [Verse]\nLine  '), '[Verse]\nLine')
		with tempfile.TemporaryDirectory() as directory:
			pack = Path(directory) / 'plain.md'
			pack.write_text('### 1 · art · Moon → `moon.png`\n> A small moon.\n',
				encoding='utf-8')
			card, = launch.parse_prompts(pack)
			# saving through an untouched lyrics field changes nothing
			launch.update_prompt(pack, 'moon.png', text='A blue moon',
				lyrics=launch.lyrics_update(card, ''))
			self.assertNotIn('*Lyrics:*', pack.read_text())
			self.assertNotIn('song', launch.parse_prompts(pack)[0])
			# real lyrics do turn the card into a song
			launch.update_prompt(pack, 'moon.png',
				lyrics=launch.lyrics_update(card, '[Chorus]\nAgain'))
			card, = launch.parse_prompts(pack)
			self.assertTrue(card['song'])
			self.assertEqual(card['lyrics'], '[Chorus]\nAgain')

	def test_song_skill_text_keeps_the_body_and_drops_front_matter(self):
		text = launch.song_skill_text()
		self.assertTrue(text.startswith('# Songwriting'))
		self.assertIn('section labels', text)
		self.assertNotIn('name: songwriting', text)
		self.assertFalse(text.startswith('---'))
		# a trimmed checkout still copies a usable instruction
		fallback = launch.song_skill_text(Path('/nonexistent/skill.md'))
		self.assertIn('section', fallback)
		self.assertIn('music prompt', fallback)

	def test_song_llm_prompt_embeds_skill_fields_and_return_format(self):
		message = launch.song_llm_prompt(
			'Indie folk ballad, intimate alto vocal',
			'[Chorus]\nWe start again', scope='yue2')
		self.assertIn('Songwriting for AI music generation', message)
		self.assertIn('Indie folk ballad, intimate alto vocal', message)
		self.assertIn('[Chorus]\nWe start again', message)
		self.assertIn('block "yue2"', message)
		self.assertIn('MUSIC PROMPT', message)
		self.assertIn('FORMATTED LYRICS', message)
		# an empty card still copies a usable message, never a crash
		empty = launch.song_llm_prompt()
		self.assertIn('(empty)', empty)
		self.assertIn('(none supplied)', empty)

	def test_split_song_answer_reads_only_the_sections_supplied(self):
		cases = [
			('MUSIC PROMPT\nbright jazz\n\nFORMATTED LYRICS\n[Chorus]\nhey',
			 ('bright jazz', '[Chorus]\nhey')),
			('**MUSIC PROMPT:**\nbright jazz\n\n**FORMATTED LYRICS:**\n[Verse]\nhey',
			 ('bright jazz', '[Verse]\nhey')),
			('MUSIC PROMPT: only prompt here', ('only prompt here', None)),
			('## FORMATTED LYRICS\nlyric line', (None, 'lyric line')),
			('```\nMUSIC PROMPT\nfenced prompt\n\nFORMATTED LYRICS\nfenced\n```',
			 ('fenced prompt', 'fenced')),
			('1) MUSIC PROMPT\nnum prompt\n2) FORMATTED LYRICS\nnum lyric',
			 ('num prompt', 'num lyric')),
			('plain prose about music prompts', (None, None)),
			('', (None, None)),
		]
		for answer, expected in cases:
			self.assertEqual(launch.split_song_answer(answer), expected, answer)
		# empty sections never wipe the field they would fill
		self.assertEqual(launch.split_song_answer(
			'MUSIC PROMPT\n\nFORMATTED LYRICS\n'), (None, None))
		# the copied instruction is not an answer: its own return-format
		# example must never parse into the fields
		self.assertEqual(launch.split_song_answer(
			launch.song_llm_prompt('jazz', 'la')), (None, None))

	def test_job_llm_prompt_picks_related_skills_for_each_card_kind(self):
		# a song: music prompt + lyrics + songwriting (never Stable Audio)
		song = {'media': 'audio', 'song': True, 'target': 'songs/new.opus',
			'caption': 'Indie folk ballad', 'lyrics': '[Chorus]\nWe start again'}
		message = launch.job_llm_prompt(song)
		self.assertIn('SONGWRITING SKILL', message)
		self.assertIn('Indie folk ballad', message)
		self.assertIn('[Chorus]\nWe start again', message)
		self.assertIn('FORMATTED LYRICS', message)
		# editing one vocal block adds that model's skill alongside
		message = launch.job_llm_prompt(song, text='new style',
			lyrics='raw words', workflow='audio_yue2_text2music_api')
		self.assertIn('SONGWRITING SKILL', message)
		self.assertIn('YUE2-MUSIC SKILL', message)
		self.assertIn('raw words', message)
		# an instrumental card: its model's skill, no songwriting/lyrics
		audio = {'media': 'audio', 'adapter': 'stable-audio',
			'target': 'cues/whoosh.flac', 'caption': 'A soft whoosh.'}
		message = launch.job_llm_prompt(audio)
		self.assertIn('STABLE-AUDIO-3 SKILL', message)
		self.assertNotIn('SONGWRITING SKILL', message)
		self.assertNotIn('SOURCE LYRICS', message)
		self.assertIn('MUSIC PROMPT', message)
		# an image card: the skills of its *For:* blocks (here also seamless)
		image = {'target': 'moon.png',
			'workflow_prompts': {'image_moss_image_seamless_t2i': 'a moon'},
			'fallback_texts': ['a moon over the sea'], 'texts': ['a moon over the sea'],
			'caption': 'a moon over the sea'}
		message = launch.job_llm_prompt(image)
		self.assertIn('MOSS-IMAGE SKILL', message)
		self.assertIn('SEAMLESS-TEXTURES SKILL', message)
		self.assertIn('a moon over the sea', message)
		self.assertIn('\nPROMPT\n<the improved prompt>', message)
		# one named block being edited: only that model's skill
		message = launch.job_llm_prompt(image, text='edited block',
			workflow='image_moss_image_seamless_t2i')
		self.assertIn('MOSS-IMAGE SKILL', message)
		# a card with no model hint still copies a usable generic message
		message = launch.job_llm_prompt({'target': 'x.png', 'caption': 'plain'})
		self.assertIn('PROMPT SKILL', message)
		self.assertIn('plain', message)
		self.assertEqual(launch.split_llm_answer(message), (None, None))

	def test_split_llm_answer_reads_generic_prompt_sections(self):
		cases = [
			('PROMPT\nbright poster, ink wash', ('bright poster, ink wash', None)),
			('**PROMPT:**\nbright poster', ('bright poster', None)),
			('IMPROVED PROMPT\nbetter text', ('better text', None)),
			('PROMPT: inline prompt', ('inline prompt', None)),
			('LYRICS\n[Chorus]\nhey', (None, '[Chorus]\nhey')),
			('MUSIC PROMPT\njazz\n\nLYRICS\nla\nla', ('jazz', 'la\nla')),
		]
		for answer, expected in cases:
			self.assertEqual(launch.split_llm_answer(answer), expected, answer)
			self.assertEqual(launch.split_song_answer(answer), expected, answer)
		# an empty generic section never wipes the field it would fill
		self.assertEqual(launch.split_llm_answer('PROMPT\n\n'), (None, None))

	def test_gallery_copy_prompt_skill_button_is_on_every_card(self):
		"""Regression: the button used to exist only on audio cards (in a
		crowded right-aligned footer corner and the editor's lyrics row),
		so image prompts had no copy-with-skill at all and a new song's
		editor never even opened after the validation crash."""
		source = (HERE / 'gallery.py').read_text(encoding='utf-8')
		footer = source.split('# ---- footer buttons')[1].split('def _toggle')[0]
		self.assertIn('"Copy prompt + skill"', footer)
		self.assertNotIn('AUDIO_EXTS', footer)   # not gated on audio cards
		self.assertIn('copy_prompt_for_llm', footer)
		# the editor's LLM row is unconditional and reloads unsaved fields
		self.assertIn('def _copy_prompt_for_llm', source)
		self.assertIn('def _paste_llm_answer', source)
		editor = source.split('def start_edit')[1].split('def _copy_prompt_for_llm')[0]
		self.assertIn('"Copy prompt + skill"', editor)
		self.assertIn('"Paste LLM result"', editor)
		# the LLM row is built before (and outside) the audio-only
		# lyrics-field condition below it
		lyrics_if = editor.index('the lyrics field belongs under the main prompt')
		self.assertLess(editor.index('llm_row = tk.Frame'), lyrics_if)

	def test_gallery_parses_prompts_through_launch_not_a_bare_core(self):
		"""gallery.py imports launch only: a bare `core.` in a callback
		raises NameError the moment the button is pressed (the reported
		'+ song' crash), so every engine call must go through launch.core."""
		import re
		source = (HERE / 'gallery.py').read_text(encoding='utf-8')
		self.assertEqual(re.findall(r'(?<![\w.])core\.', source), [])

	def test_attach_files_updates_project_and_rejects_duplicate_item_id(self):
		with tempfile.TemporaryDirectory() as directory:
			root = Path(directory)
			project = root / 'project.json'
			project.write_text(json.dumps(dict(name='test', prompts=[], workflows='workflows', output='out')))
			pack, duplicate = root / 'one.md', root / 'two.md'
			for path in (pack, duplicate):
				path.write_text('### 1 · art · Moon → `art/moon.jpg`\n*ID: moon-card*\n> A moon\n', encoding='utf-8')
			previous = launch.PROJECT_PATH
			try:
				launch.use_project(project)
				self.assertEqual(launch.attach_prompt_files([pack]), 1)
				self.assertEqual(launch.attach_prompt_files([pack]), 0)
				with self.assertRaisesRegex(SystemExit, 'duplicate prompt item ID'):
					launch.attach_prompt_files([duplicate])
				self.assertEqual(json.loads(project.read_text())['prompts'], ['one.md'])
			finally:
				launch.use_project(previous)

	def test_js_prompt_pack_binds_both_models(self):
		import prompt_js
		stable_text = 'TrackType: Music, Genre: Blues'
		yue_style = 'Delta blues, instrumental guitar'
		packs = [
			# Music Tree style: plain const arrays, no module.exports needed.
			"""const stableAudioPrompts = [
				{ genre_id: 'blues', sample_id: 'main', seconds: 30, steps: 8,
					text: 'TrackType: Music, Genre: Blues' },
				{ genre_id: 'jazz', seconds: 20, text: 'TrackType: Music, Genre: Jazz' },
			];
			const yue2Prompts = [
				{ genre_id: 'blues', style: 'Delta blues, instrumental guitar' },
				{ genre_id: 'jazz', style: 'Cool jazz combos' },
			];""",
				# an explicit export of the composed list
			"""module.exports = {list: [{genre_id:'blues', sample_id:'main',
				stable:{text:'TrackType: Music, Genre: Blues', seconds:30, steps:8},
				yue2:{style:'Delta blues, instrumental guitar', lyrics:''}}]};""",
			# composed rows straight in one const (no list wrapper)
			"""const prompts = [{genre_id: 'blues', sample_id: 'main',
				stable: {text: 'TrackType: Music, Genre: Blues', seconds: 30, steps: 8},
				yue2: {style: 'Delta blues, instrumental guitar', lyrics: ''}}];""",
			# one flat model-specific array (js/prompts/stable-audio.js shape)
			"""const stableAudioPrompts = [{genre_id: 'blues', sample_id: 'main',
				seconds: 30, steps: 8, text: 'TrackType: Music, Genre: Blues'}];""",
		]
		with tempfile.TemporaryDirectory() as tmp:
			path = Path(tmp) / 'music prompts.js'
			for pack in packs:
				path.write_text(pack, encoding='utf-8')
				items = core.music.read_pack(prompt_js.read(path))
				stable = next(item for item in items if item['adapter'] == 'stable-audio')
				self.assertEqual(stable['genre_id'], 'blues')
				self.assertEqual((stable['text'], stable['seconds'], stable['steps']),
					(stable_text, 30, 8))
				if len(items) > 1:
					yue = next(item for item in items if item['adapter'] == 'yue2')
					self.assertEqual((yue['style'], yue['lyrics']), (yue_style, ''))
		self.assertEqual(stable['sample_id'], 'main')
		flat_stable, = core.music.read_pack([{'genre_id': 'blues', 'text': 'flat stable',
			'seconds': 20}])
		flat_yue, = core.music.read_pack([{'genre_id': 'blues', 'style': 'flat YuE'}])
		self.assertEqual((flat_stable['adapter'], flat_stable['steps']), ('stable-audio', 8))
		self.assertEqual((flat_yue['adapter'], flat_yue['sample_id']), ('yue2', 'main'))
		flat_ace, = core.music.read_pack([{'genre_id': 'blues', 'caption': 'flat ACE',
			'duration': 90}])
		self.assertEqual((flat_ace['adapter'], flat_ace['caption'], flat_ace['duration']),
			('ace-music-flash', 'flat ACE', 90))
		with tempfile.TemporaryDirectory() as ace_tmp:
			ace_path = Path(ace_tmp) / 'ace prompts.js'
			ace_path.write_text("const aceMusicFlashPrompts = [{genre_id: 'blues', sample_id: 'main', "
				"caption: 'ACE from JS', lyrics: '[Verse]\\nla', seconds: 45}];", encoding='utf-8')
			ace_item, = core.music.read_pack(prompt_js.read(ace_path))
			self.assertEqual((ace_item['adapter'], ace_item['text'], ace_item['duration']),
				('ace-music-flash', 'ACE from JS', 45))

	def test_js_prompt_pack_accepts_guarded_commonjs_export(self):
		import prompt_js
		with tempfile.TemporaryDirectory() as tmp:
			path = Path(tmp) / 'guarded.js'
			path.write_text("const stableAudioPrompts = [{genre_id:'blues'}]; "
				"if (typeof module !== 'undefined') { module.exports = {stableAudioPrompts}; }", encoding='utf-8')
			data = prompt_js.read(path)
			self.assertEqual(data[0]['genre_id'], 'blues')

	def test_js_prompt_pack_parses_js_syntax(self):
		import prompt_js
		pack = (
			"const title = 'Blues \"takes\"';  // line comment\n"
			"/* block\n   comment */\n"
			"const seconds = 30;\n"
			"const stableAudioPrompts = [\n"
			"\t{\n"
			"\t\t'genre_id': \"blues\", sample_id: 'main', seconds, steps: 8,\n"
			"\t\ttext: `A raw Delta blues shuffle at 92 BPM`,\n"
			"\t},\n"
			"];\n"
			"const yue2Prompts = [{genre_id: 'blues', style: 'Delta \\'blues\\''}];\n"
			"export default { stableAudioPrompts, yue2Prompts, title, seconds };\n")
		with tempfile.TemporaryDirectory() as tmp:
			path = Path(tmp) / 'syntax.js'
			path.write_text(pack, encoding='utf-8')
			items = core.music.read_pack(prompt_js.read(path))
			stable, = [item for item in items if item['adapter'] == 'stable-audio']
			yue, = [item for item in items if item['adapter'] == 'yue2']
			self.assertEqual(stable['text'], 'A raw Delta blues shuffle at 92 BPM')
			self.assertEqual((stable['seconds'], stable['steps']), (30, 8))
			self.assertEqual(yue['style'], "Delta 'blues'")
			path.write_text("export const stableAudioPrompts = "
				"[{genre_id: 'blues', seconds: 4.5, text: 'x'}];", encoding='utf-8')
			item, = core.music.read_pack(prompt_js.read(path))
		self.assertEqual((item['adapter'], item['seconds']), ('stable-audio', 4.5))

	def test_js_prompt_pack_rejects_bad_files(self):
		import prompt_js
		broken = [
			'const prompts = [;',                               # syntax error
			'throw new Error("bad prompt source");',            # not a data file
			'const stableAudioPrompts = []; const extra = [];',  # ambiguous arrays
			'const audio = `intro ${genre}`;',                  # interpolation
			'const prompts = {list: [5]};',                     # rows must be objects
		]
		with tempfile.TemporaryDirectory() as tmp:
			path = Path(tmp) / 'broken.js'
			for text in broken:
				path.write_text(text, encoding='utf-8')
				with self.subTest(text=text), self.assertRaises(SystemExit) as err:
					prompt_js.read(path)
				self.assertIn(path.name, str(err.exception))

	def test_music_pack_rejects_bad_rows(self):
		bad_packs = [
			{'list': [{'genre_id': 'blues', 'yue2': {'lyrics': ''}}]},
			{'list': [{'genre_id': 'blues', 'ace': {'lyrics': ''}}]},
			{'list': [{'genre_id': 'blues', 'ace': {'caption': 'x', 'duration': 601}}]},
			{'list': [{'genre_id': 'blues', 'ace': {'caption': 'x' * 4097}}]},
			{'list': [{'genre_id': 'blues', 'stable': {'text': 'x', 'seconds': 0}}]},
			{'list': [{'genre_id': 'Blues', 'yue2': {'style': 'x'}}]},
			{'list': [{'genre_id': 'blues', 'sample_id': 'main', 'yue2': {'style': 'x'}},
				{'genre_id': 'blues', 'sample_id': 'main', 'yue2': {'style': 'y'}}]},
		]
		with tempfile.TemporaryDirectory() as tmp:
			path = Path(tmp) / 'invalid-pack.json'
			for pack in bad_packs:
				path.write_text(json.dumps(pack), encoding='utf-8')
				with self.subTest(pack=pack), self.assertRaises(SystemExit):
					core.music.read_pack(path)

	def test_audio_prompts_cross_supported_models(self):
		stable = json.loads(STABLE_WF.read_text(encoding='utf-8'))
		ace = json.loads(ACE_WF.read_text(encoding='utf-8'))
		music_item = dict(media='audio', adapter='yue2', situation='music', type='blues')
		cue_item = dict(media='audio', adapter='stable-audio', situation='sound', type='launch')
		ace_item = dict(media='audio', adapter='ace-music-flash', situation='music', type='blues')
		self.assertTrue(core.music.supports(stable, music_item))
		self.assertTrue(core.music.supports(stable, cue_item))
		self.assertEqual(core.music.adapter(ace), 'ace-music-flash')
		self.assertTrue(core.music.supports(ace, music_item))
		self.assertTrue(core.music.supports(ace, cue_item))
		self.assertTrue(core.music.supports(ace, ace_item))

	def test_seed_matches_across_music_models(self):
		import prompt_js
		pack = """const stableAudioPrompts = [{genre_id:'blues', sample_id:'main',
			seconds:30, steps:8, text:'Stable prompt'}];
		const yue2Prompts = [{genre_id:'blues', style:'YuE prompt', lyrics:''}];"""
		with tempfile.TemporaryDirectory() as tmp:
			path = Path(tmp) / 'pack.js'
			path.write_text(pack, encoding='utf-8')
			items = core.music.read_pack(prompt_js.read(path))
			args = settings(seed=4100, variants=2, out=tmp)
			stable_jobs = core.make_jobs(items, args, ['audio_stable_audio_3_medium_api'])
			yue_jobs = core.make_jobs(items, args, ['audio_yue2_text2music_api'])
			ace_jobs = core.make_jobs(items, args, ['audio_ace_music_flash_api'])
		self.assertEqual([job['seed'] for job in stable_jobs], [4100, 4101])
		self.assertEqual([job['seed'] for job in yue_jobs], [4100, 4101])
		self.assertNotEqual([job['target'] for job in stable_jobs], [job['target'] for job in yue_jobs])
		self.assertEqual([job['seed'] for job in ace_jobs], [4100, 4101])
		self.assertNotEqual([job['target'] for job in ace_jobs], [job['target'] for job in yue_jobs])
		ace_graph = core.build(ACE_WF, ace_jobs[0], args)
		self.assertEqual(ace_graph['2']['inputs']['value'], 'Stable prompt')
		stable_graph = core.build(STABLE_WF, stable_jobs[0], args)
		metadata = core.music.provenance(stable_graph, stable_jobs[0])
		self.assertEqual(metadata['genre_id'], 'blues')
		self.assertNotIn('cue', metadata)

	def test_ace_bindings_patch_and_provenance(self):
		template = json.loads(ACE_WF.read_text(encoding='utf-8'))
		self.assertEqual(core.music.adapter(template), 'ace-music-flash')
		self.assertEqual(template['2']['inputs']['value'], '##prompt')
		self.assertEqual(template['3']['inputs']['value'], '##lyrics')
		self.assertEqual(template['4']['inputs']['value'], 120)
		self.assertEqual(template['5']['inputs']['seed'], 0)
		pack = {'list': [{'genre_id': 'blues', 'sample_id': 'main',
			'ace': {'caption': 'Delta blues, solo guitar', 'lyrics': '[Verse]\nOne line',
			'duration': 180}}]}
		items = core.music.read_pack(pack)
		ace_item, = items
		self.assertEqual((ace_item['adapter'], ace_item['caption'], ace_item['duration']),
			('ace-music-flash', 'Delta blues, solo guitar', 180))
		args = settings(seed=4100, out='/tmp/ace-generator-test')
		job, = core.make_jobs(items, args, ['audio_ace_music_flash_api'])
		before = json.dumps(template)
		graph = core.patch_graph(template, job, args)
		self.assertEqual(json.dumps(template), before)
		caption, lyrics, seed, loader = core.music.bindings(graph)
		self.assertEqual((caption['value'], lyrics['value'], seed['seed']),
			('Delta blues, solo guitar', '[Verse]\nOne line', 4100))
		self.assertEqual(loader['ckpt_name'], 'ace_music_v1_flash_int8_convrot.safetensors')
		self.assertEqual(core.music.duration_binding(graph)['value'], 180)
		self.assertEqual(graph['10']['inputs']['steps'], 15)
		self.assertEqual(graph['13']['inputs']['filename_prefix'],
			'test/blues/audio_ace_music_flash_api/main/take-1')
		self.assertNotIn('##prompt', json.dumps(graph))
		meta = core.music.provenance(graph, job)
		self.assertEqual((meta['checkpoint'], meta['caption'], meta['duration'], meta['seed']),
			('ace_music_v1_flash_int8_convrot.safetensors', 'Delta blues, solo guitar', 180, 4100))
		self.assertEqual((meta['genre_id'], meta['sample_id'], meta['take']), ('blues', 'main', 1))
		# a YuE2-only pack crosses over: style becomes the caption and the
		# graph's own 120 s duration stands (no ace duration was authored)
		cross = core.music.read_pack({'samples': [dict(genre_id='jazz', sample_id='main',
			style='Cool jazz', lyrics='')]})
		cross_job, = core.make_jobs(cross, args, ['audio_ace_music_flash_api'])
		cross_graph = core.build(ACE_WF, cross_job, args)
		caption, lyrics, _, _ = core.music.bindings(cross_graph)
		self.assertEqual((caption['value'], lyrics['value']), ('Cool jazz', ''))
		self.assertEqual(core.music.duration_binding(cross_graph)['value'], 120)

	def test_music_tree_checkout_autodetect(self):
		import prompt_js
		pack_text = ("module.exports = {list: [{genre_id: 'blues', sample_id: 'main', "
			"stable: {text: 'x', seconds: 30}, yue2: {style: 'y'}}]};")
		with tempfile.TemporaryDirectory() as directory:
			root = Path(directory)
			generator = root / 'image-batch-generator'
			generator.mkdir()
			checkout = root / 'music-tree'
			(checkout / 'js').mkdir(parents=True)
			pack = checkout / 'js' / 'prompts.js'
			pack.write_text(pack_text, encoding='utf-8')
			self.assertEqual(prompt_js.find_checkout(generator), pack)
			self.assertEqual(prompt_js.locate('music-tree', root=generator), pack)
			self.assertEqual(prompt_js.locate('../music-tree/js/prompts.js', generator), pack)
			self.assertEqual(prompt_js.locate(str(pack), generator), pack)
			self.assertEqual(len(core.music.read_pack(prompt_js.read(pack))), 2)
			# per-model exports beside the composed pack
			per_model = checkout / 'js' / 'prompts' / 'stable-audio.js'
			per_model.parent.mkdir(parents=True)
			per_model.write_text("const stableAudioPrompts = "
				"[{genre_id: 'blues', seconds: 30, text: 'x'}];", encoding='utf-8')
			self.assertEqual(prompt_js.sibling_packs(pack), [per_model])
			self.assertEqual(prompt_js.locate('music-tree/stable-audio', root=generator),
				per_model)
			self.assertEqual(len(core.music.read_pack(prompt_js.read(per_model))), 1)
			# a checkout inside the generator folder is found too
			inside = root / 'inside' / 'generator'
			inside.mkdir(parents=True)
			(inside / 'music-tree' / 'js').mkdir(parents=True)
			(inside / 'music-tree' / 'js' / 'prompts.js').write_text(pack_text, encoding='utf-8')
			self.assertEqual(prompt_js.find_checkout(inside),
				inside / 'music-tree' / 'js' / 'prompts.js')
			# a renamed checkout still matches via the catalog marker
			fork_root = root / 'renamed'
			fork_gen = fork_root / 'generator'
			fork_gen.mkdir(parents=True)
			renamed = fork_root / 'music-tree-fork'
			(renamed / 'js').mkdir(parents=True)
			(renamed / 'js' / 'catalog.js').write_text('module.exports = {genres: []};',
				encoding='utf-8')
			(renamed / 'js' / 'prompts.js').write_text(pack_text, encoding='utf-8')
			self.assertEqual(prompt_js.find_checkout(fork_gen), renamed / 'js' / 'prompts.js')
			# nothing around: no match, and unrelated names stay unresolved
			empty = root / 'isolated' / 'generator'
			empty.mkdir(parents=True)
			self.assertIsNone(prompt_js.find_checkout(empty))
			self.assertIsNone(prompt_js.locate('textures', root=empty))

	def test_js_composer_reads_guardless_if_and_runtime_glue(self):
		"""The real Music Tree files: braceless `if` export guards, object
		methods and publish() calls must not stop the read (it used to fail
		with "expected '{'" on yue2.js:182)."""
		import prompt_js
		guard = ("const yue2Prompts = [{genre_id: 'blues', sample_id: 'main', "
			"lyrics: '', style: 'Delta blues'}];\n"
			"if (typeof module !== 'undefined' && module.exports) module.exports = yue2Prompts;\n")
		composer = """const generationPrompts = {
	models: { yue2: { label: 'YuE2', workflow: 'audio_yue2_text2music_api' } },
	list: [],
	publish(stableList, yue2List) {
		this.list = [];
		return this;
	},
	get(genreId) {
		return this.byGenre[genreId] || null;
	}
};
if (typeof module !== 'undefined' && module.exports) {
	generationPrompts.publish(require('./prompts/yue2.js'));
	module.exports = generationPrompts;
}
"""
		with tempfile.TemporaryDirectory() as tmp:
			root = Path(tmp) / 'music-tree'
			(root / 'js' / 'prompts').mkdir(parents=True)
			(root / 'js' / 'prompts' / 'stable-audio.js').write_text(
				"const stableAudioPrompts = [{genre_id: 'jazz', sample_id: 'main', "
				"seconds: 30, steps: 8, text: 'Tags'}]\n"
				"if (typeof module !== 'undefined' && module.exports) "
				"module.exports = stableAudioPrompts;\n", encoding='utf-8')
			(root / 'js' / 'prompts' / 'yue2.js').write_text(guard, encoding='utf-8')
			composed = root / 'js' / 'prompts.js'
			composed.write_text(composer, encoding='utf-8')
			# per-model export: the braceless guard is enough
			self.assertEqual(len(core.music.read_pack(prompt_js.read(
				root / 'js' / 'prompts' / 'yue2.js'))), 1)
			# composer: model metadata and object methods are runtime glue,
			# and the empty static list is rebuilt from the sibling packs
			with contextlib.redirect_stdout(io.StringIO()) as printed:
				pack = prompt_js.read(composed)
			self.assertIn('prompts.js: composed 1 from prompts/stable-audio.js '
				'+ 1 from prompts/yue2.js', printed.getvalue())
			self.assertEqual(pack['models']['yue2']['workflow'], 'audio_yue2_text2music_api')
			self.assertEqual([row['genre_id'] for row in pack['list']], ['jazz', 'blues'])
			items = core.music.read_pack(pack)
			self.assertEqual(sorted((item['adapter'], item['genre_id']) for item in items),
				[('stable-audio', 'jazz'), ('yue2', 'blues')])
			# object members that are code, not data: the data keys survive
			glue = Path(tmp) / 'glue.js'
			glue.write_text("const base = { genre_id: 'blues', sample_id: 'main' };\n"
				"const pack = {\n"
				"\t...base,\n"
				"\tstable: { text: 'Tags', seconds: 30 },\n"
				"\tasync go() { return 'x,y'; },\n"
				"\tget list() { return []; },\n"
				"\t['computed']: 1,\n\n"
				"\tlabel: 'Blues',\n"
				"};\n"
				"module.exports = { list: [pack] };\n", encoding='utf-8')
			row, = prompt_js.read(glue)['list']
			self.assertEqual((row['label'], row['stable']['seconds']), ('Blues', 30))
			self.assertNotIn('computed', row)
			# a real, unreadable composer still names its file
			composed.write_text('const runtime = []; runtime.push(1);',
				encoding='utf-8')
			with self.assertRaises(SystemExit) as err:
				core.music.read_pack(prompt_js.read(composed))
			self.assertIn('prompts.js', str(err.exception))

	def test_cli_autodetects_music_tree_pack(self):
		import prompt_js
		with tempfile.TemporaryDirectory() as directory:
			root = Path(directory)
			generator = root / 'generator'
			generator.mkdir()
			checkout = root / 'music-tree'
			(checkout / 'js').mkdir(parents=True)
			(checkout / 'js' / 'prompts.js').write_text(
				"const stableAudioPrompts = [{genre_id: 'blues', sample_id: 'main', "
				"seconds: 30, steps: 8, text: 'Blues take'}];\n"
				"const yue2Prompts = [{genre_id: 'blues', style: 'Delta blues'}];",
				encoding='utf-8')
			project = generator / 'projects' / 'music-tree.json'
			project.parent.mkdir(parents=True)
			project.write_text(json.dumps(dict(name='music-tree', prompts=[],
				workflows=str(HERE / 'workflows'), output=str(root / 'out'))), encoding='utf-8')
			blank = generator / 'projects' / 'blank.json'
			blank.write_text(json.dumps(dict(name='blank', prompts=[],
				workflows=str(HERE / 'workflows'), output=str(root / 'out2'))), encoding='utf-8')
			previous = prompt_js.HERE
			try:
				prompt_js.HERE = generator
				with contextlib.redirect_stdout(io.StringIO()) as printed:
					self.assertEqual(core.main(['--project', str(project), '--list']), 0)
				self.assertIn('auto-detected Music Tree prompt pack', printed.getvalue())
				self.assertIn('blues', printed.getvalue())
				with contextlib.redirect_stdout(io.StringIO()) as printed:
					self.assertEqual(core.main(['--project', str(project),
						'--prompts', 'music-tree', '--list']), 0)
				self.assertIn('blues', printed.getvalue())
				# an unrelated project is not fed music prompts silently
				with contextlib.redirect_stdout(io.StringIO()):
					with self.assertRaisesRegex(SystemExit, 'no prompt packs configured'):
						core.main(['--project', str(blank), '--list'])
			finally:
				prompt_js.HERE = previous

	def test_music_bindings_and_model_isolation(self):
		with tempfile.TemporaryDirectory() as directory:
			pack = Path(directory) / 'samples.json'
			lyrics = '[Verse]\nTest one\n\n[Chorus]\nTest two'
			pack.write_text(json.dumps({'samples': [dict(genre_id='blues', sample_id='fixture',
				style='Test style', lyrics=lyrics)]}))
			items = core.read_prompts(pack)
			base = settings(out=directory, variants=2)
			changed = settings(out=directory, variants=2, set=['33:15.ckpt_name="other/model.safetensors"'])
			jobs = core.make_jobs(items, base, list(core.WORKFLOWS))
			other = core.make_jobs(items, changed, [AUDIO_WF.stem])
			self.assertEqual(len(jobs), 6)
			self.assertEqual([job['workflow'] for job in jobs],
				[ACE_WF.stem] * 2 + [STABLE_WF.stem] * 2 + [AUDIO_WF.stem] * 2)
			self.assertEqual([job['seed'] for job in jobs[:2]], [42, 43])
			self.assertNotEqual(jobs[0]['workflow'], jobs[2]['workflow'])
			self.assertEqual([job['seed'] for job in other], [42, 43])
			self.assertTrue(all(a['target'] != b['target'] for a, b in zip(jobs, other)))
			template = json.loads(AUDIO_WF.read_text())
			before = json.dumps(template)
			graph = core.patch_graph(template, jobs[4], base)
			self.assertEqual(json.dumps(template), before)
			self.assertEqual(graph['33:36']['inputs']['value'], 'Test style')
			self.assertEqual(graph['33:37']['inputs']['value'], lyrics)
			self.assertEqual(graph['33:34']['inputs']['seed'], 42)
			for nid in ('33:8', '33:24', '33:25'):
				self.assertEqual(graph[nid]['inputs']['seed'], ['33:34', 0])
			self.assertEqual(core.music.provenance(graph, jobs[4])['checkpoint'],
				'yue2_3b_int8_convrot.safetensors')
			pack.write_text(json.dumps({'samples': [dict(genre_id='../bad', sample_id='x', style='x')]}))
			with self.assertRaisesRegex(SystemExit, 'lowercase slugs'):
				core.read_prompts(pack)

	def test_gravity_cue_settings_and_seed_match_filtered_runs(self):
		with tempfile.TemporaryDirectory() as directory:
			pack = Path(directory) / 'cues.json'
			pack.write_text(json.dumps(dict(aim=[dict(id='loop', text='Loop', seconds=7, steps=8)],
				armed=[], launch=[dict(id='impact', text='Impact', seconds=4.5, steps=10)], fly=[])))
			items = core.read_prompts(pack)
			args = settings(out=directory, variants=2, seed=None)
			jobs = core.make_jobs(items, args, list(core.WORKFLOWS), auto_default=STABLE_WF.stem)
			self.assertEqual(len(jobs), 12)
			self.assertEqual([job['workflow'] for job in jobs[:4]], [ACE_WF.stem] * 4)
			self.assertEqual([job['workflow'] for job in jobs[4:8]], [STABLE_WF.stem] * 4)
			self.assertEqual([job['workflow'] for job in jobs[8:]], [AUDIO_WF.stem] * 4)
			self.assertEqual([job['seed'] for job in jobs[:4]], [None] * 4)
			self.assertEqual([job['seed'] for job in jobs[4:8]], [4100, 4101, 4200, 4201])
			selected = core.select(items, 'launch', 'both')
			self.assertEqual(core.make_jobs(selected, args, [STABLE_WF.stem]), jobs[6:8])
			job = jobs[6]
			graph = core.build(STABLE_WF, job, args)
			self.assertEqual(graph['6']['inputs']['text'], 'Impact')
			self.assertEqual(graph['7']['inputs']['text'], '')
			self.assertEqual(graph['11']['inputs']['seconds'], 4.5)
			self.assertEqual(graph['3']['inputs']['steps'], 10)
			self.assertEqual(graph['3']['inputs']['seed'], 4200)
			changed = settings(out=directory, steps=9, seed=None)
			new, = core.make_jobs(selected, changed, [STABLE_WF.stem])
			self.assertNotEqual(job['target'], new['target'])
			self.assertEqual(core.music.provenance(graph, job)['cue'], 'launch')

	def test_gallery_combines_model_specific_music_prompts(self):
		pack = {'list': [{'genre_id': 'blues', 'sample_id': 'main',
			'stable': {'text': 'Stable narrative', 'seconds': 30, 'steps': 8},
			'yue2': {'style': 'YuE tags', 'lyrics': ''},
			'ace': {'caption': 'ACE caption', 'lyrics': '[Verse]\nla', 'duration': 180}}]}
		with tempfile.TemporaryDirectory() as directory:
			path = Path(directory) / 'prompts.json'
			path.write_text(json.dumps(pack), encoding='utf-8')
			card, = launch.parse_prompts(path)
		self.assertEqual(card['adapter'], 'music-pack')
		self.assertEqual(card['selected_adapter'], 'stable-audio')
		self.assertEqual(launch.caption_for(card, STABLE_WF.stem), 'Stable narrative')
		self.assertEqual(launch.caption_for(card, AUDIO_WF.stem), 'YuE tags')
		self.assertEqual(launch.caption_for(card, ACE_WF.stem), 'ACE caption')
		stable_graph = launch.patch_workflow(json.loads(STABLE_WF.read_text()), card, 4100,
			settings(no_slg=True), STABLE_WF.stem)
		positive, *_ = core.music.stable_bindings(stable_graph)
		self.assertEqual(positive['text'], 'Stable narrative')
		self.assertTrue(launch.compatible(json.loads(STABLE_WF.read_text()), card))
		self.assertTrue(launch.compatible(json.loads(AUDIO_WF.read_text()), card))
		card['selected_adapter'] = 'yue2'
		self.assertTrue(launch.compatible(json.loads(STABLE_WF.read_text()), card))
		self.assertTrue(launch.compatible(json.loads(AUDIO_WF.read_text()), card))
		graph = launch.patch_workflow(json.loads(AUDIO_WF.read_text()), card, 4100,
			settings(no_slg=True), AUDIO_WF.stem)
		self.assertEqual((graph['33:36']['inputs']['value'], graph['33:37']['inputs']['value']),
			('YuE tags', ''))
		ace_graph = launch.patch_workflow(json.loads(ACE_WF.read_text()), card, 4100,
			settings(no_slg=True), ACE_WF.stem)
		self.assertEqual((ace_graph['2']['inputs']['value'], ace_graph['3']['inputs']['value'],
			ace_graph['4']['inputs']['value']), ('ACE caption', '[Verse]\nla', 180))

	def test_per_model_packs_keep_their_own_adapter_and_suggestion(self):
		"""stable-audio.js, yue2.js and ace-music-flash.js are separate prompt files: each card
		carries one model block and proposes that model's own workflow."""
		with tempfile.TemporaryDirectory() as directory:
			root = Path(directory)
			stable = root / 'stable-audio.js'
			stable.write_text("const stableAudioPrompts = [{genre_id: 'blues', "
				"sample_id: 'main', seconds: 30, steps: 8, text: 'Stable blues'}];",
				encoding='utf-8')
			yue = root / 'yue2.js'
			yue.write_text("const yue2Prompts = [{genre_id: 'blues', sample_id: 'main', "
				"lyrics: '', style: 'Delta blues'}];", encoding='utf-8')
			ace = root / 'ace-music-flash.js'
			ace.write_text("const aceMusicFlashPrompts = [{genre_id: 'blues', "
				"sample_id: 'main', caption: 'ACE blues', lyrics: '', duration: 90}];",
				encoding='utf-8')
			sjob, = launch.parse_prompts(stable)
			yjob, = launch.parse_prompts(yue)
			ajob, = launch.parse_prompts(ace)
		self.assertEqual(sjob['adapter'], 'stable-audio')
		self.assertEqual(yjob['adapter'], 'yue2')
		self.assertEqual(launch.proposed_for(sjob), ('stable-audio',))
		self.assertEqual(launch.proposed_for(yjob), ('yue2',))
		self.assertEqual(launch.caption_for(sjob, STABLE_WF.stem), 'Stable blues')
		self.assertEqual(launch.caption_for(yjob, AUDIO_WF.stem), 'Delta blues')
		self.assertEqual(ajob['adapter'], 'ace-music-flash')
		self.assertEqual(launch.proposed_for(ajob), ('ace-music-flash',))
		self.assertEqual(launch.caption_for(ajob, ACE_WF.stem), 'ACE blues')

	def test_gallery_routes_gravity_cue_through_all_enabled_audio_workflows(self):
		with tempfile.TemporaryDirectory() as directory:
			pack = Path(directory) / 'cues.json'
			pack.write_text(json.dumps(dict(aim=[], armed=[], fly=[dict(
				id='loop', text='Bright synth arpeggio', seconds=5, steps=8)], launch=[])))
			card, = launch.parse_prompts(pack)
			self.assertTrue(launch.enabled_for(card, STABLE_WF, {}))
			self.assertTrue(launch.enabled_for(card, AUDIO_WF, {}))
			state = {'workflows': {STABLE_WF.name: False, AUDIO_WF.name: True}}
			self.assertEqual([p for p in (STABLE_WF, AUDIO_WF) if launch.enabled_for(card, p, state)], [AUDIO_WF])
			yue = json.loads(AUDIO_WF.read_text())
			self.assertTrue(launch.compatible(yue, card))
			graph = launch.patch_workflow(yue, card, 123, settings(no_slg=True), AUDIO_WF.stem)
			style, lyrics, seed, _ = core.music.bindings(graph)
			self.assertEqual((style['value'], lyrics['value'], seed['seed']), ('Bright synth arpeggio', '', 123))
			self.assertEqual(graph['33:8']['inputs']['steps'], yue['33:8']['inputs']['steps'])
			self.assertEqual(graph['33:25']['inputs']['max_duration'], yue['33:25']['inputs']['max_duration'])
			self.assertEqual(yue['33:36']['inputs']['value'], '##prompt')
			self.assertEqual(yue['33:37']['inputs']['value'], '##lyrics')
			meta = core.music.provenance(graph, dict(card, variant=0))
			self.assertEqual((meta['cue'], meta['sample_id']), ('fly', 'loop'))
			self.assertEqual(meta['checkpoint'], 'yue2_3b_int8_convrot.safetensors')
			ace_template = json.loads(ACE_WF.read_text())
			self.assertTrue(launch.compatible(ace_template, card))
			ace_graph = launch.patch_workflow(ace_template, card, 123, settings(no_slg=True), ACE_WF.stem)
			caption, lyrics, seed, _ = core.music.bindings(ace_graph)
			self.assertEqual((caption['value'], lyrics['value'], seed['seed']),
				('Bright synth arpeggio', '', 123))
			self.assertEqual(ace_graph['4']['inputs']['value'], ace_template['4']['inputs']['value'])
			ace_meta = core.music.provenance(ace_graph, dict(card, variant=0))
			self.assertEqual(ace_meta['checkpoint'], 'ace_music_v1_flash_int8_convrot.safetensors')
			self.assertEqual((ace_meta['cue'], ace_meta['caption']), ('fly', 'Bright synth arpeggio'))

	@unittest.skipUnless(importlib.util.find_spec('PIL') and
		importlib.util.find_spec('tkinter'), 'Pillow or Tkinter is not installed')
	def test_half_shift_is_the_offset_tile_check(self):
		# the viewer's tile check is the same roll tools/tile_check.py writes
		# as .offset.png: half right and half down, size kept, quadrants moved
		from PIL import Image
		from gallery import half_shift
		image = Image.new('RGB', (6, 4))
		for y in range(4):
			for x in range(6):
				image.putpixel((x, y), (x, y, 7))
		shifted = half_shift(image)
		self.assertEqual(shifted.size, image.size)
		dx, dy = 3, 2
		for y in range(4):
			for x in range(6):
				self.assertEqual(shifted.getpixel((x, y)),
					image.getpixel(((x - dx) % 6, (y - dy) % 4)))
		# the left edge lands on the centre column and the top edge on the
		# centre row: where a tile that does not wrap shows its seam
		edge = Image.new('RGB', (6, 4), 'blue')
		edge.paste((255, 0, 0), (0, 0, 1, 4))
		self.assertEqual(half_shift(edge).getpixel((dx - 1, 1)), (255, 0, 0))
		top = Image.new('RGB', (6, 4), 'blue')
		top.paste((255, 0, 0), (0, 0, 6, 1))
		self.assertEqual(half_shift(top).getpixel((1, dy - 1)), (255, 0, 0))
		# alpha survives the paste, and a 1-pixel side is left alone
		rgba = Image.new('RGBA', (6, 4), (10, 20, 30, 200))
		rgba.paste((0, 0, 0, 0), (0, 0, 3, 4))
		alphas = {half_shift(rgba).getpixel((x, y))[3]
			for x in range(6) for y in range(4)}
		self.assertEqual(alphas, {0, 200})
		line = Image.new('RGB', (1, 4), 'white')
		self.assertIs(half_shift(line), line)

	def test_audio_preview_reuses_one_native_player_and_stops_before_switch(self):
		from audio_preview import ReusableAudioPlayer

		events = []
		class FakeBackend:
			playing = False
			def load_file(self, path):
				events.append(('load', path))
			def play(self):
				self.playing = True
				events.append(('play',))
			def stop(self):
				self.playing = False
				events.append(('stop',))
			def close(self):
				events.append(('close',))

		instances = []
		def make_backend():
			backend = FakeBackend()
			instances.append(backend)
			return backend

		player = ReusableAudioPlayer(make_backend)
		a, b = Path('first take.opus'), Path('second take.flac')
		player.play(a)
		self.assertTrue(player.playing)
		player.play(b)
		self.assertTrue(player.playing)
		self.assertEqual(player.path, b)
		self.assertEqual(len(instances), 1)
		self.assertEqual(events, [('load', str(a)), ('play',), ('stop',),
			('load', str(b)), ('play',)])
		player.stop()
		self.assertFalse(player.playing)
		self.assertIsNone(player.path)
		player.close()
		self.assertEqual(len(instances), 1)
		self.assertEqual(events[-2:], [('stop',), ('close',)])

	def test_audio_preview_does_not_load_a_new_track_if_stop_fails(self):
		from audio_preview import ReusableAudioPlayer

		backend = Mock()
		backend.playing = True
		player = ReusableAudioPlayer(lambda: backend)
		player.play('already-playing.opus')
		backend.reset_mock()
		backend.stop.side_effect = OSError('device did not stop')
		with self.assertRaisesRegex(OSError, 'did not stop'):
			player.play('must-not-overlap.flac')
		backend.load_file.assert_not_called()
		backend.play.assert_not_called()
		self.assertEqual(player.path, Path('already-playing.opus'))

	@unittest.skipUnless(importlib.util.find_spec('tkinter'), 'Tkinter is not installed')
	def test_disabled_prompt_file_is_removed_from_gallery_prompt_list(self):
		from gallery import App

		body = SimpleNamespace(winfo_children=lambda: [], update_idletasks=Mock())
		area = SimpleNamespace(top=lambda: 0, body=body, refresh=Mock(), move_to=Mock())
		app = SimpleNamespace(
			_resize_job=None, list_area=area, visible_keys=['hidden', 'shown'], selected=0,
			job_order=['hidden', 'shown'], job_md={'hidden': 'off.md', 'shown': 'on.md'},
			md_enabled=lambda name: name == 'on.md', matches=lambda _key: True,
			cards={}, grid_cells={}, _grid_photo={}, mode=App.GRID, GRID=App.GRID,
			_build_grid=Mock(), _paint_selection=Mock(), columns=lambda: 1,
			update_sidebar_stats=Mock())
		self.assertEqual(App.rebuild_cards(app), 1)
		self.assertEqual(app.visible_keys, ['shown'])
		self.assertEqual(app.selected, -1)
		app._build_grid.assert_called_once_with(['shown'])

	def test_tile_check_reads_wrap_edges_and_writes_previews(self):
		from tools.tile_check import analyse, read_png, write_png

		def row(*levels):
			return b''.join(bytes([level, level, level]) for level in levels)

		with tempfile.TemporaryDirectory() as directory:
			path = Path(directory) / 'tile.png'
			# a triangular brightness ramp tiles exactly: the wrap step equals
			# the interior step
			seamless = [row(0, 10, 20, 10), row(0, 10, 20, 10)]
			write_png(path, 4, 2, 3, seamless)
			width, height, channels, rows = read_png(path)
			self.assertEqual((width, height, channels, 3), (4, 2, 3, 3))
			self.assertEqual(rows, seamless)
			self.assertAlmostEqual(analyse(width, height, channels, rows)['horizontal'][2], 1.0)
			# a ramp that jumps at the wrap is what a missing tiling pass looks like
			seamed = [row(0, 10, 20, 30), row(0, 10, 20, 30)]
			self.assertAlmostEqual(analyse(4, 2, 3, seamed)['horizontal'][2], 3.0)

	def test_queue_collect_image_video_and_audio(self):
		requests = []
		class Handler(BaseHTTPRequestHandler):
			def log_message(self, *args):
				pass

			def do_POST(self):
				data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
				requests.append(data)
				self.send_response(200)
				self.end_headers()
				self.wfile.write(json.dumps({'prompt_id': str(len(requests))}).encode())

			def do_GET(self):
				self.send_response(200)
				self.end_headers()
				if self.path.startswith('/view?'):
					self.wfile.write(b'fixture-media')
					return
				pid = self.path.rsplit('/', 1)[-1]
				graph = requests[int(pid) - 1]['prompt']
				key, filename = {'audio': ('audio', 'render.flac'), 'video': ('videos', 'render.mp4'),
					'image': ('images', 'render.png')}[core.workflow_media(graph)]
				entry = {'status': {'status_str': 'success'}, 'outputs': {'save': {
					key: [{'filename': filename, 'type': 'output'}]}}}
				self.wfile.write(json.dumps({pid: entry}).encode())

		server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
		thread = threading.Thread(target=server.serve_forever, daemon=True)
		thread.start()
		try:
			with tempfile.TemporaryDirectory() as directory:
				root = Path(directory)
				for workflow, situation, count in [('moss', 'career', 8), ('video', 'video', 2)]:
					with contextlib.redirect_stdout(io.StringIO()):
						result = core.main(['--server', f'http://127.0.0.1:{server.server_port}',
							'--workflow', workflow, '--situation', situation, '--wait',
							'--out', str(root), '--manifest', str(root / 'manifest.json')])
					self.assertEqual(result, 0)
					self.assertEqual(len(list((root / situation).iterdir())), count)
				self.assertTrue(all('queue_manager' in r['extra_data'] and
					'extra_pnginfo' not in r['extra_data'] and r['prompt'] for r in requests))
				pack = root / 'samples.json'
				pack.write_text(json.dumps({'samples': [dict(genre_id='blues',
					sample_id='fixture', style='Test style', lyrics='[Verse]\nTest line')]}))
				options = ['--project', str(HERE / 'projects/music-tree.json'), '--out', str(root / 'music'),
					'--server', f'http://127.0.0.1:{server.server_port}']
				with contextlib.redirect_stdout(io.StringIO()):
					self.assertEqual(core.main(options + ['--prompts', str(pack), '--seed', '42']), 0)
					self.assertEqual(core.main(options + ['--collect']), 0)
					count = len(requests)
					self.assertEqual(core.main(options + ['--prompts', str(pack), '--seed', '42']), 0)
					self.assertEqual(len(requests), count)
				audios = list((root / 'music').rglob('*.flac'))
				self.assertTrue(audios)
				audio = next(path for path in audios
					if json.loads(path.with_suffix('.flac.json').read_text())['workflow'] == STABLE_WF.stem)
				self.assertEqual(audio.read_bytes(), b'fixture-media')
				metadata = json.loads(audio.with_suffix('.flac.json').read_text())
				self.assertEqual(metadata['genre_id'], 'blues')
				self.assertEqual(metadata['workflow'], STABLE_WF.stem)
				self.assertEqual({json.loads(path.with_suffix('.flac.json').read_text())['workflow']
					for path in audios}, {STABLE_WF.stem, AUDIO_WF.stem, ACE_WF.stem})
				self.assertEqual(metadata['seed'], 42)

				cues = root / 'cues.json'
				cues.write_text(json.dumps(dict(aim=[], armed=[], fly=[], launch=[dict(
					id='fixture', text='Impact <test>', seconds=4.5, steps=10)])))
				out = root / 'gravity sounds'
				with contextlib.redirect_stdout(io.StringIO()):
					self.assertEqual(core.main(['--project', str(HERE / 'projects/gravity-sounds.json'),
						'--out', str(out), '--server', f'http://127.0.0.1:{server.server_port}',
						'--prompts', str(cues), '--wait']), 0)
				page, count = build_audition(out)
				self.assertEqual(count, 3)
				audition = page.read_text()
				self.assertIn('Impact &lt;test&gt;', audition)
				self.assertIn('steps: 10', audition)
				take, = out.glob(f'launch/{STABLE_WF.stem}/**/take-1.flac')
				self.assertIn(take.relative_to(out).as_posix(), audition)

				with contextlib.redirect_stdout(io.StringIO()):
					self.assertEqual(core.main(['--project', str(HERE / 'projects/gravity-sounds.json'),
						'--out', str(out), '--server', f'http://127.0.0.1:{server.server_port}',
						'--prompts', str(cues), '--workflow', AUDIO_WF.stem, '--wait']), 0)
				take, = out.glob(f'launch/{AUDIO_WF.stem}/**/take-1.flac')
				meta = json.loads(take.with_suffix('.flac.json').read_text())
				self.assertEqual((meta['cue'], meta['sample_id'], meta['style']), ('launch', 'fixture', 'Impact <test>'))
				self.assertEqual(meta['workflow'], AUDIO_WF.stem)
				self.assertEqual(meta['lyrics'], '')

		finally:
			server.shutdown()
			server.server_close()
			thread.join()


if __name__ == '__main__':
	unittest.main()
