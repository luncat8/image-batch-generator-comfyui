# Gravity Trajectory sound compatibility

**Source of truth:** keep the authored cues in Gravity Trajectory's `sounds/generator/prompts.json`; the Stable Audio project reads that upstream bank directly. The two experimental music-model banks below are local adaptations. The two generators have different jobs: this repo's ComfyUI workflow renders candidate audio, while Gravity's `sounds/generator/generate.py --select` imports a chosen candidate, prepares runtime files, and updates `pack.js`. So the upstream tool does not replace candidate generation or auditioning. If you do not need to render and choose new samples, you can skip this project's sound-generation workflow and simply use the upstream prompts/tooling.

Gravity Trajectory (reviewed at `1bd3eb1`) has four runtime sample slots: `aim` and `armed` loop; `launch` and `fly` are one-shots. The selected-samples engine reads `sounds/selected/pack.js` and falls back to synths for missing or unplayable cues. The default Voronoi engine does not require audio files.

The bundled `audio_stable_audio_3_medium_api.json` is the ComfyUI candidate renderer. Use a recent ComfyUI with `stable_audio_3_medium.safetensors` under `models/checkpoints` and `t5gemma_b_b_ul2.safetensors` under `models/text_encoders`. See Gravity's [model notes](https://github.com/luncat8/gravity-trajectory/blob/1bd3eb1/sounds/generator/model-research.md) for setup and shipping-license considerations.

```sh
python comfy_queue.py --project projects/gravity-sounds.json \
  --prompts /path/to/gravity-trajectory/sounds/generator/prompts.json \
  --variants 2 --dry-run --dump output/gravity-sound-graphs
```

The full pack produces 24 jobs with two takes per prompt. `--types launch` runs a small pilot. The graph uses the pack's duration and steps per row; `--steps` overrides steps. Seeds match the upstream ordering and default base (`4100 + 100 × prompt index + take index`, with zero-based indices). Filtering cues does not renumber the prompts. Candidate paths distinguish the checkpoint and effective graph settings, so a change to the seed, duration, or sampling settings does not overwrite another take.

Replace `--dry-run` with `--wait` to generate and collect, or collect later with `python comfy_queue.py --project projects/gravity-sounds.json --collect`. Then run `python tools/audio_audition.py output/gravity-sounds` and open the generated `audition.html` to compare candidates.

## YuE2 and ACE Music Flash banks

Both banks adapt all 12 cues from the [upstream prompt bank](https://github.com/luncat8/gravity-trajectory/blob/ed6a77bb411e4e972447a994b4f9d190972db1db/sounds/generator/prompts.json), preserving cue groups, IDs, and order for comparison. The wording is rewritten per model — not Stable Audio text with the field renamed — following [`skills/yue2-music/`](../skills/yue2-music/SKILL.md) and [`skills/ace-music-flash/`](../skills/ace-music-flash/SKILL.md). Select the matching project in the gallery or specify its workflow in the CLI:

```sh
python comfy_queue.py --project projects/gravity-sounds-yue2.json \
  --workflow audio_yue2_text2music_api --dry-run
python comfy_queue.py --project projects/gravity-sounds-flash.json \
  --workflow audio_ace_music_flash_api --dry-run
```

[YuE2](gravity-sounds/yue2.json) uses comma-tag styles (`Instrumental, genre, instruments, characteristics, BPM`) and blank lyrics. Stable Audio syntax (`TrackType:`, `VocalType:`, `Length:`) is dropped; drones and impacts are framed as instrumental genres (`dark ambient drone`, `cinematic impact`) with static harmony and no melody, and the `fly` cues keep their BPMs as style hints. It inherits the workflow's duration ceiling (override with `--length`, e.g. `--length 10` to match the longest cue) and may still generate vocals — empty lyrics do not guarantee an instrumental in the bundled graph, which has no Vocal→Ins edit.

[Flash](gravity-sounds/flash.json) uses paragraph captions in ACE order (genre, voice, instruments, mood, production, tempo hint) and blank lyrics, which ACE reliably reads as `[Instrumental]`. The source durations are kept as per-cue ceilings. Neither bank carries over Stable Audio's sampling steps. These are audition banks, not replacements for the game's duration-controlled sound effects.

**Keep installation game-side.** From the Gravity Trajectory checkout, use its existing command with an absolute path to the selected candidate and ffmpeg on `PATH`:

```sh
python sounds/generator/generate.py --select 'launch=/absolute/path/to/take-1.flac'
```

The game tool prepares browser-friendly WAVs, crossfades `aim`/`armed` loop boundaries, trims and fades one-shots, and updates `pack.js`. Pick **Selected samples** in the game to test the result. The generation tool should not overwrite selected assets, change the runtime engine, or duplicate game-specific processing. Before shipping, audition loop seams, levels, and one-shot tails in-game.
