# Music Tree generation plan

1. **Separate reusable skills from project material.** Keep model instructions in [`skills/`](../skills/README.md). Keep the genre brief, editorial choices and future prompt pack in this project.
2. **Generate and collect model-specific audio.** Use a JSON or plain JavaScript music pack with separate Stable Audio and YuE2 prompt blocks, route each block only to its compatible audio graph, and use the same seed sequence for aligned takes. JavaScript packs are parsed directly in Python (top-level `const` arrays or `module.exports`; no Node dependency); the runtime glue in Music Tree's composer is skipped, and an empty composed `list` is rebuilt from `js/prompts/stable-audio.js` + `js/prompts/yue2.js`. Store outputs by genre, workflow, checkpoint, sample and take; save provenance alongside the audio. The CLI and desktop gallery can both queue and preview audio candidates.
3. **Author and audit coverage.** Music Tree composes its authoritative genre IDs from `js/catalog.js` and `js/lineages/` (44 IDs at reviewed commit `ae566c2`). Export the current inventory and use its IDs verbatim, with consistent sample IDs for equivalent takes. Compare the authored pack against that inventory before a bulk run. Keep genre cues and vocal/instrumental requirements in a project brief. No prompts are authored in this phase.
4. **Pilot, then publish.** Render a few distinct genres, check playback, duration and genre fidelity, then render all genres. When adding a second model family, add graph bindings for it rather than rewriting the pack. Compare the same sample IDs and take numbers. Build a relative-URL index from collected sidecars for Music Tree to consume offline, group by `genre_id`, and add model selection without replacing its existing two-bar Web Audio studies. Browser playback, index publishing and instrumental ABC editing are deferred.

## Using the CLI

```sh
node tools/music-tree-genres.cjs /path/to/music-tree > genres.json
python comfy_queue.py --project projects/music-tree.json --seed 42 --dry-run --dump output/music-tree-graphs
# After checking the graph, replace --dry-run with --wait (or collect later):
python comfy_queue.py --project projects/music-tree.json --collect
```

With the Music Tree checkout sitting next to this repo under the same parent
directory, the prompt pack needs no path at all: the project above (empty
`prompts`) and `--prompts music-tree` both pick up `<parent>/music-tree/js/prompts.js`
automatically. `--prompts music-tree/stable-audio` selects the per-model export.

The inventory is reference data, not a prompt pack. The JSON `samples` format remains supported for YuE2 and Gravity cue packs. Music Tree's composed `js/prompts.js` may also be passed directly; its `list` entries contain `genre_id`, optional `sample_id` (default `main`), and `stable` / `yue2` / `ace` blocks. The pack file may also declare plain top-level `const stableAudioPrompts` / `yue2Prompts` arrays — they are paired per `genre_id`/`sample_id` into the composed form (no `module.exports` or Node needed). Stable Audio reads `text`, `seconds`, and optional `steps` (default 8); YuE2 reads `style` and optional `lyrics` (default empty); ACE Music Flash reads `caption`, optional `lyrics`, and optional `duration` (seconds, up to 600). The two model-specific flat exports `js/prompts/stable-audio.js` and `js/prompts/yue2.js` work too. IDs must be lowercase alphanumeric slugs with optional hyphen or underscore separators. Use `--types` to select genre IDs and `--variants` for repeated takes. With `--seed`, equivalent genre/sample takes get the same sequence across workflows: `base seed + pack row index * 100 + take index`. Use a recent ComfyUI with the bundled YuE2/ACE nodes and the checkpoint named in the graph. Use `--set` for model-specific settings; for example, `--set 33:25.max_duration=45` (YuE2) or `--set 4.value=180` (ACE duration).

Collected files live at `output/music-tree/<genre>/<workflow>/<checkpoint-stem>--<digest>/<sample>/take-1.<format>` (format from ComfyUI). The digest distinguishes full checkpoint names, including names in different subdirectories. Each audio file has a `.json` sidecar with the exact checkpoint name, workflow, genre/sample IDs, effective style, lyrics and seed, and ComfyUI prompt ID. An existing take is skipped unless `--force` is set; use separate output roots or workflow names if comparing settings or seeds beyond the checkpoint. Attach the pack in the desktop gallery to queue and preview candidates there;
the gallery lists `js/prompts/stable-audio.js` and `js/prompts/yue2.js` as
separate prompt files, each with a `◎` button that selects its own proposed
workflow for every prompt in that file.

For local listening before export, run `python tools/audio_audition.py output/music-tree` and open the generated `audition.html`. It uses relative media paths and does not require a server.
