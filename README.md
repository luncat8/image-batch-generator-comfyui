# image-batch-generator-comfyui

Standalone ComfyUI batch generator for game art: queue caption packs from a
project's `prompts.md`, render them through shared ComfyUI API-format
workflows, collect the results, and browse them in a thumbnail gallery.

Extracted from `gravity-trajectory/photos/generator` so the tool is
decoupled from any single game repo. Each game keeps its own prompts; this
repo holds the tool, the shared workflows, and project pointers.

**Core tools use only Python 3.9+ standard library.** Pillow is optional and
only makes gallery thumbnails nicer. Gallery audio preview uses the optional
`just-playback` miniaudio backend for in-process playback without an external
player. Enable it with `python -m pip install -r requirements-audio.txt`.

## Quickstart

1. **Point it at ComfyUI.** Start ComfyUI (default `http://127.0.0.1:8188`,
   override with `--server` or the `COMFYUI` env var).
2. **List the captions** of the default project (gravity-trajectory):
   ```sh
   python3 comfy_queue.py --list
   ```
3. **Queue the missing ones** and wait for the renders:
   ```sh
   python3 comfy_queue.py --wait
   ```
4. **Browse / pick** in the gallery:
   ```sh
   ./gallery.sh            # or gallery.bat on Windows
   ```

Pick a different project any time:

```sh
python3 comfy_queue.py --list-projects          # see what's installed
python3 comfy_queue.py --project projects/arc-steam.json --list
python3 launch.py --project projects/kerot.json --list
./gallery.sh --project projects/kerot.json
```

## Layout

```text
comfy_queue.py     queue captions into ComfyUI, collect the renders (CLI)
launch.py          gallery batch runner over the same queue engine
gallery.py/.sh/.bat   Tk thumbnail gallery: view, pick, batch, delete
tools/tile_check.py  repeat a texture 3x3, measure its wrap seams (stdlib only)
test_generator.py  offline regression suite (python -m unittest test_generator)
new_project.py     create a new project skeleton
workflows/         shared ComfyUI API-format graphs (add once, use everywhere)
templates/         pack templates a new prompt file is created from (prompts.md, song.md)
projects/          one <game>.json + <game>/prompts.md per game
output/            git-ignored renders, state.toml, per-game manifests
```

## Projects

A project JSON describes one game's caption pack. Projects auto-discover:
drop a JSON into `projects/` and it appears in `--list-projects` and the
gallery with zero setup. Fields:

| key | meaning |
| --- | --- |
| `name` | display name (also the ComfyUI output prefix) |
| `prompts` | prompt Markdown files, relative to the JSON |
| `workflows` | workflow directory (usually `../workflows`) |
| `output` | render output directory, relative to the JSON |
| `gallery_output` | where the gallery looks for renders (default: `output`) |
| `prefix` | ComfyUI filename prefix |
| `default_workflow` | workflow stem used without `--workflow` |
| `category_sizes` | optional `{category: [aspect_ratio, megapixels]}` map |

Create a new game with `python3 new_project.py <name>` (see
[`projects/README.md`](projects/README.md) for the caption Markdown format).

## The four installed projects

| project | prompts | renders |
| --- | --- | --- |
| `gravity-trajectory` | `projects/gravity/` (18 + 5 caption packs) | `output/gravity/` |
| `arc-steam` | `projects/arc-steam/prompts.md` (18 captions) | `output/arc-steam/` |
| `kerot` | `projects/kerot/prompts.md` (17 captions) | `output/kerot/` |
| `seamless-textures` | `projects/textures/prompts.md` (12 tileable materials) | `output/textures/` |
| `textures-moss` | `projects/textures-moss/prompts.md` (same 12, MOSS wording) | `output/textures-moss/` |

`seamless-textures` is the generator's own material pack, not a game: its
recipe and tiling notes live in [`skills/seamless-textures/`](skills/seamless-textures/SKILL.md).

The game repos keep their own prompts: `gravity-trajectory/photos/prompts.md`,
`arc-steam`'s prompt pack, and `KeRot-minigame/img/prompts.md`. The copies in
`projects/` here are the generator's working copies; keep them in sync when a
game's captions change (or register the game's own file via `+ add project…`
in the gallery).

## Workflows

`workflows/*.json` are ComfyUI "Save (API format)" exports, used as
templates: the prompt, seed, size and output prefix are patched per caption;
everything else stays as exported. Every JSON in the directory is picked up
automatically — export a new graph from ComfyUI, drop it in, done. Nodes are
located by `class_type`, never by exported node ids, so re-exporting does not
break the scripts.

| workflow | model | notes |
| --- | --- | --- |
| `image_krea2_turbo_t2i_int8` | Krea 2 Turbo (int8) | 8 steps, CFG 1, prompt refiner on |
| `image_moss_image_t2i` | MOSS-Image SFT (int8) | 25 steps, CFG 2.5, refiner and optional SLG |
| `image_moss_image_base_t2i` | MOSS-Image Base (int8) | Base checkpoint, 1:1 / 1 MP, expander on; official 50 steps via `--set 18:7.steps=50` |
| `image_moss_image_seamless_t2i` | MOSS-Image SFT + tiling | 30 steps; `SeamlessTileModelDiT` + `MakeCircularVAEDiT` (**Universal-Seamless-Tiles**) |
| `image_moss_image_tile_control_seamless` | MOSS-Image SFT + **MOSS-LLLite V1 tile control** | 30 steps; seamless draft → `MossLLLiteApply` → second pass. Needs Universal-Seamless-Tiles **and** [ComfyUI-MOSS-LLLite](https://github.com/X-absurd/ComfyUI-MOSS-LLLite) with `MOSS-LLLite-Tile-V1.safetensors` in `models/model_patches/` |
| `image_qwen_image_2_1_t2i` | Qwen-Image 2.1 (int8) | 25 steps, `TextEncodeQwenImage21` with a negative prompt, KV cache, 2K-capable, optional PE step off |
| `image_z_image_turbo` | Z-Image Turbo | 8 steps, CFG 1, ResolutionSelector |
| `image_z_image_turbo_seamless_t2i` | Z-Image Turbo + tiling | 16 steps; **needs [ComfyUI-Universal-Seamless-Tiles](https://github.com/OliverCrosby/ComfyUI-Universal-Seamless-Tiles)** for `SeamlessTileModelDiT` / `MakeCircularVAEDiT` |
| `image_sensenova_u16_t2i` | SenseNova U1.6 (int8) | 4 MP / 16:9, self-correction loop and PE on, seeds in `Int (Seed)` |
| `image_minimax_h3_image_t2i` | MiniMax H3 Image (int8) | 6 steps, CFG 1, 16 MP, expander returns `expanded_caption` |
| `video_minimax_pika_h3_flex_t2v_api` | MiniMax H3 + Pika LoRA | video, ManualSigmas |
| `audio_stable_audio_3_medium_api` | Stable Audio 3 Medium | audio, SFX / instrument / music |
| `audio_yue2_text2music_api` | YuE2 3B (int8) | audio, style + lyrics |
| `audio_ace_music_flash_api` | ACE Music Flash v1 (int8) | audio, caption + lyrics, ABC plan |

The Krea 2, MOSS-Image, Qwen-Image 2.1 and Z-Image Turbo graphs are adapted
from the [Comfy-Org workflow templates](https://github.com/Comfy-Org/workflow_templates)
benchmarks: prompt text replaced by `##prompt`, benchmark LoRAs and seeds
replaced by the repo's own defaults.

A graph still needs the `##prompt` marker in the text node that should receive
the caption. `--negative` is written to `CLIPTextEncode` or to
`TextEncodeQwenImage21.negative_prompt`, and the saver may be `SaveImage` or
`SaveImageAdvanced`. A seed wired from a primitive (SenseNova's `Int (Seed)`)
is written to that primitive, so the wiring and the per-iteration addend
survive; when steps/CFG are switch-wired instead of literal, `--steps`/`--cfg`
refuse loudly and point at `--set`. Model-specific prompt writing lives in
[`skills/`](skills/README.md) — ERNIE-Image is the one template still not
bundled as an API graph.

A short part of a stem picks the plainest match: `--workflow moss` is the SFT
graph, not the Base or seamless one, and `--workflow z_image` is the plain
turbo graph, not the variant that needs extra nodes.

Jobs carry Queue Manager labels in `extra_data.queue_manager` (`name` and
`workflow_id`), not an empty `extra_pnginfo.workflow`. ComfyUI can therefore
reopen newly generated files from their embedded API prompt instead of loading
an empty canvas. This requires a recent Queue Manager version that supports API
jobs without editor workflow metadata; older versions may crash the prompt
worker and should be updated. Files generated before this change still contain
the empty workflow metadata and need to be regenerated to use this fix. The
native ComfyUI queue's load-workflow action may require editor workflow metadata;
Queue Manager's current load action supports API prompts.

## CLI reference (comfy_queue.py)

```text
--list / --list-projects   print the caption pack or the discovered projects
--project PATH             project JSON (default: gravity, else first found)
--workflow NAME            template stem or unique part (default: project's)
--types / --situation      filter captions (default: all / both)
--variants N               pictures per caption (default 1)
--seed N                   base seed (default: the template's own seed)
--size WxH / --aspect / --megapixels   resolution overrides
--length SECONDS            audio/video length; 0 or omitted = each workflow's own
--set NODE.INPUT=VALUE     raw template patch, repeatable
--out DIR                  output directory (default: the project's output)
--wait                     download renders as they finish
--collect                  only download jobs already in the manifest
--force                    redo captions that already have art
--dry-run                  print the jobs, queue nothing
```

## Gallery

`./gallery.sh` opens a Tk window with one card per caption: thumbnail, prompt
text, target path, checkbox state (remembered in `output/<game>/state.toml`),
variation count, and a batch button that queues the checked cards through
every enabled workflow. A normal run is the prompt × workflow cross-product;
`*For:*` blocks suggest text, but do not restrict which workflows can receive
it. Cards can be deleted (with undo, files go to
`output/<game>/.trash/`). The project selector at the top switches between
installed projects in-place; `+ add project…` registers an external project
JSON for the session (persisted in `projects.json`, git-ignored).

Prompts are edited **in the list, never in a separate window**: `Edit prompt`
(or a double-click on the caption) opens the card's own form — category,
title, target, the prompt text and, for songs, the lyrics field below it —
and `Save` writes it back to the Markdown pack in one parse-checked write.
The **+** button beside each file in the Prompt files list appends an
**empty prompt** to that exact file, reveals it and opens its editor;
`+ prompt` in the toolbar does the same through a file chooser, and
`+ from template` appends the selected model's default prompt from
`prompt_templates.json` (first checked workflow that has one wins; every
bundled workflow ships a starter, and when none matches the flow still
adds an empty prompt rather than refusing). Adding a prompt is never
blocked by a missing file: a project without a Markdown pack gets one
created from [`templates/`](templates/) (`prompts.md`, or `song.md` for
`+ song`) and attached to the project JSON — no "add a Markdown file
first" step — and a pack the project lists but that was deleted is
recreated from the same template the next time a prompt is added. The
small `◎` button on a prompt selects its suggested workflow(s); the same `◎`
beside a file in the Prompt files list selects the suggested workflow(s) for
every prompt in that file at once. Selecting a card with ↑ / ↓ highlights its
prompt file and suggested workflow rows in the sidebar; these are suggestions
only, and any workflow can still be checked.
Workflow fallback text is read from `prompt_defaults.json`, keyed by workflow
stem; it is distinct from the editor's prompt starters in `prompt_templates.json`.
The ↑ / ↓ buttons on a card reorder it inside its file without rebuilding the
list.

The Workflows and Prompt files lists have **select all / deselect all** above
them. `Queue all enabled` fills the queue **per workflow** by default — every
job of one graph before the next graph starts — so ComfyUI loads each model
set once instead of once per prompt card; Settings switches it back to
per-card order. The viewer names the workflow a picture was made with (from
`<slug>__s<seed>__<workflow>[_n].<ext>`) and its **tile check** checkbox (T)
shifts the picture 50% right and down — the offset preview `tools/tile_check.py`
writes — so a texture's four edges meet in the middle, where a seam shows.
The choice is remembered next to the other settings.

## Tests

```sh
python3 -m unittest test_generator
```

## Checking a tile

```sh
python3 tools/tile_check.py output/textures/ground/grass-meadow.png
python3 tools/tile_check.py output/textures --recursive -q
```

Writes `<tile>.3x3.png` and `<tile>.offset.png` next to the render and prints a
wrap-seam ratio per axis (≈1.0 clean, >1.4 visible). Exit status is 1 when any
tile fails, so it can gate a batch.

The suite is fully offline: a fake ComfyUI server covers prompt parsing,
template patching, video filtering, size/`--set` overrides, gallery slug and
filename mapping, state roundtrip, project discovery, and queue/collect for
image and video.

### Seamless textures

`projects/textures/` holds twelve tileable material captions (fabric, forest
floor, ground, citrus rind, wood, stone, metal). The default graph is
`image_z_image_turbo_seamless_t2i`, which needs the
[ComfyUI-Universal-Seamless-Tiles](https://github.com/OliverCrosby/ComfyUI-Universal-Seamless-Tiles)
custom node pack; without it, run `--workflow image_z_image_turbo` and fix the
edges afterwards. The prompt recipe, the tile check and the PBR follow-up are
in [`skills/seamless-textures/SKILL.md`](skills/seamless-textures/SKILL.md).

`projects/textures-moss.json` runs the same materials through MOSS-Image:

```sh
python3 comfy_queue.py --project projects/textures-moss.json --wait          # tile-control graph
python3 comfy_queue.py --project projects/textures-moss.json \
    --workflow image_moss_image_seamless_t2i --wait                          # rolling only
```

`image_moss_image_tile_control_seamless` chains both tricks: a seamless draft
from latent rolling + circular VAE decode, then `MossLLLiteApply` (MOSS-LLLite
V1, "tile" adapter) with that draft as the control image, re-encoded through
the *same circular VAE* into a second sampler. The adapter only engages at full
sigma, so it re-synthesises texture rather than copying pixels — the strength
knob (0.9 as shipped) trades draft fidelity against detail recovery. Install
[ComfyUI-MOSS-LLLite](https://github.com/X-absurd/ComfyUI-MOSS-LLLite) and put
`MOSS-LLLite-Tile-V1.safetensors` in `models/model_patches/`; the old
`ComfyUI-Moss-Tile-Control` directory must be removed first. Without the
adapter, use `image_moss_image_seamless_t2i`, which needs only the seamless
tile pack.

### Music generation

python -m pip install -r requirements-audio.txt

The batch CLI supports Stable Audio, YuE2 and ACE Music Flash packs in JSON or plain JavaScript, collects model provenance, and writes `genre_id` into all models' sidecars. JavaScript packs are parsed directly — top-level `const` arrays (`stableAudioPrompts`, `yue2Prompts`, …) and `module.exports` both work, with no Node dependency. Runtime glue is skipped, not rejected: braceless `if (…) module.exports = …;` guards, object methods and `publish(…)` calls all load, and a composer whose `list` is filled at run time (`js/prompts.js`) is rebuilt from its sibling `js/prompts/stable-audio.js` + `js/prompts/yue2.js`, reported on one console line. A composed Music Tree `js/prompts.js` pack gives each model its own prompt block; run each workflow with the same seed and variant count to compare aligned takes:

```sh
python3 comfy_queue.py --prompts music-tree \
  --types blues --workflow audio_stable_audio_3_medium_api --seed 4100 --variants 2
python3 comfy_queue.py --prompts music-tree \
  --types blues --workflow audio_yue2_text2music_api --seed 4100 --variants 2
python3 comfy_queue.py --prompts music-tree \
  --types blues --workflow audio_ace_music_flash_api --seed 4100 --variants 2
```

**Global length.** `--length SECONDS` (CLI) and the gallery's `length` slider (toolbar, beside variations) set the length of every audio and video graph queued in one run. 0 (the slider's *inherit* end, or omitting the flag) keeps each workflow's own length: ACE's duration primitive, YuE2's `max_duration`, Stable Audio's latent `seconds`, or the MiniMax video's seconds primitive. A value above 0 redefines it, and it overrides a pack's own per-prompt duration. Each graph is bound by its structure, and an out-of-range value is refused for that workflow instead of clamped. Ranges: ACE 0–600 s, Stable Audio 0–380 s, YuE2 0–600 s, video 1–15 s (the video range is an assumption, not documented for the local graph). Image graphs ignore it. The batch runner (`launch.py`) reads the same saved value.

ACE packs carry their own `ace` block (`caption`, optional `lyrics`, optional `duration` in seconds up to 600); without one, the fallback block's text becomes the caption and the graph's 120 s duration applies. Prompt-writing rules are in [`skills/ace-music-flash/SKILL.md`](skills/ace-music-flash/SKILL.md).

**Song prompts in the gallery.** Use `+ song` to add a Markdown card with separate music-prompt and lyrics fields (on a project with no pack yet it creates one from [`templates/song.md`](templates/song.md)). Its `*Lyrics:*` anchor marks the card as a song; the bundled YuE2 and ACE workflows expose the `##lyrics` node anchor and receive the lyrics independently from the style/caption. Song cards only queue to lyrics-capable YuE2 and ACE workflows (not Stable Audio) — if neither is enabled the queue says so instead of failing silently. The lyrics anchor is written only when the field has text or the card is already a song, so saving never converts a card by accident. Every card — song, instrumental, image, or video — carries a **Copy prompt + skill** button in its footer, and the inline editor carries the same pair of buttons (right under the prompt field, above the lyrics field on a song) for **every** card, not only audio ones. It copies the current prompt text — for a song, the music prompt and the lyrics together, read from the unsaved editor fields when you copy there — plus the related skill file(s) from [`skills/`](skills/README.md) (the songwriting skill, and a vocal model's skill too when you are editing its block; an instrumental card's model skill; an image card's workflow skills from its *For:* blocks) as one paste-ready message, so the LLM needs no repo context to improve them. Paste that message into any LLM, then press **Paste LLM result** in the editor to drop the answer's labeled sections — `MUSIC PROMPT` and/or `FORMATTED LYRICS` for a song, `MUSIC PROMPT` for instrumental audio, `PROMPT` otherwise — straight back into the same fields (only the sections the answer carries are written), check them, Ctrl+Enter to save, and queue. The focused songwriting skill covers vocal songs separately from instrumental and SFX prompts.

When the Music Tree checkout sits next to this repo under the same parent directory, it is detected automatically: `--prompts music-tree` resolves to its `js/prompts.js`, `--prompts music-tree/stable-audio` to the per-model export, and the shipped `projects/music-tree.json` (which leaves `prompts` empty) picks the pack up without any flag. The desktop gallery (and the `launch.py` batch it runs) lists that checkout's two per-model packs (`stable-audio.js`, `yue2.js`) as separate prompt files, each with a `◎` button that selects its own proposed workflow for every prompt in the file. Two sibling `const` arrays are paired per `genre_id`/`sample_id` into the composed form.

After Music Tree audio takes are collected, the CLI and desktop gallery run the checkout's `tools/build-generated-index.cjs` when available. That canonical builder copies compatible takes into the Music Tree checkout's `generated/` asset tree and refreshes `generated/index.js`, so the site's Generated tab can play them. Node.js must be on `PATH`; source renders and sidecars remain in this generator's configured output folder.

See the [Music Tree plan and commands](projects/music-tree-plan.md), [audio pack format](projects/README.md), and centralized [prompt-writing skills](skills/README.md).

For Stable Audio 3 game cues, see [Gravity Trajectory sound compatibility](projects/gravity-sounds.md). All audio workflows can build an offline audition page with `python tools/audio_audition.py <output-directory>`.
