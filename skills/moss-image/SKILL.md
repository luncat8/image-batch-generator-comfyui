---
name: moss-image
description: Write MOSS-Image captions, layout prompts and settings for the bundled ComfyUI text-to-image graph.
---

# MOSS-Image prompt writing

MOSS-Image is OpenMOSS's open-weights 5B single-stream DiT. It was trained on captions of finished images, reads prompts of up to about 4K tokens, and is strongest where placement and typography matter.

- **Caption the finished image.** Write what the picture shows, not an instruction: "A minimalist café menu on cream paper, photographed flat, header ...", never "make me a menu". The bundled graph's expander (`18:16`, the If/Else switch in front of the text encoder) rewrites short briefs in this shape; turn it off with `--no-refine` or a `*For:*` block to control the wording yourself.
- **Order: subject → action → setting → light → camera or medium → mood.** Put what the image is about first. Concrete words beat quality words: "soft north-window light" changes the render, "beautiful lighting" mostly does not.
- **Text: quote it, place it, break it.** Put every line of copy in double quotes, one quoted line per rendered line, and name its role (`huge title`, `details line`). The model wraps text on its own, not always where you want it: write real newlines or `\n` in the prompt when a break matters. Keep small copy short; long small-type lines are the first thing to garble.
- **Layout boxes beat positional prose.** For posters, cards and UI, use the template's bounding-box / layout-prompt node instead of hand-writing coordinates: box coordinates and their origin depend on the node's own convention, so let the node emit the layout prompt. In plain prose, use words — left, right, top, bottom, foreground.
- **Keep the negative short.** The template ships `nsfw, worst quality, bad anatomy, watermark, jpeg artifact`; extend it sparingly. Long negative lists mostly fight the caption.
- **Iterate one change at a time.** Generate two to four takes from the first prompt, pick the closest, then change the light, the framing or one sentence — with the same seed if the composition should hold.

## Bundled graph settings

Two graphs ship: `image_moss_image_t2i.json` (SFT, 25 steps) and `image_moss_image_base_t2i.json` (Base, the official 50-step recipe). Both run `qwen3.5_9b` (`type: moss_image`), `flux2-vae_small`, an `EmptyFlux2LatentImage` driven by a ResolutionSelector, and an optional Skip Layer Guidance node (`single_layers` = 22) behind a model switch.

| | SFT — `image_moss_image_t2i` | Base — `image_moss_image_base_t2i` |
| --- | --- | --- |
| Checkpoint | `moss_image_sft_int8_convrot` | `moss_image_base_int8_convrot` |
| Steps / CFG / sampler | 25 / 2.5 / `er_sde` | 25 / 2.5 / `er_sde` as exported; official Base is 50 / 3–6 / `euler` |
| SLG switch | `18:24` (on) | `18:32` (off as exported) |
| Expander | TextGenerate `18:11` behind `18:16` | TextGenerateV2 `18:34` behind `18:16` |
| Default size | 3:2 at 1.5 MP | 1:1 at 1 MP |

`--workflow moss` still picks the SFT graph (the shortest stem wins); the Base one stays reachable as `--workflow moss_image_base`.

- **Steps and CFG.** The SFT graph takes `--steps`/`--cfg` on its sampler. The Base export wires steps from primitives instead, so `--steps` refuses loudly - patch the sampler with `--set 18:7.steps=50 --set 18:7.cfg=3` for the official recipe.
- **SLG.** Skip layer 22 costs another model pass per step. The SFT graph ships it on (`18:24`); the Base graph ships it off (`18:32`).
- **Size.** ResolutionSelector, sides divisible by 16: `--size 1536x1024`, `--aspect`, `--megapixels`. The Base graph opens at 1:1 / 1 MP.
- **Expander.** On by default in both graphs; `--no-refine` flips the `18:16` switch and keeps the wording.

- **Materials: use the seamless graphs.** For tileable game textures pick `image_moss_image_tile_control_seamless` (MOSS-LLLite V1 tile adapter over a rolling draft) or `image_moss_image_seamless_t2i`, and write from `projects/textures-moss/prompts.md` - constraints first, "no text, no labels" last. See [the seamless skill](../seamless-textures/SKILL.md).
- **Sentences for text and layout, tags only for booru-style art.** Tag order the model's guide suggests is quality, score, meta, year, character, series, artist, general — but for anything with copy or a designed layout, prose is clearly better.

Sources: [ComfyUI MOSS-Image tutorial](https://docs.comfy.org/tutorials/image/moss-image/moss-image), [OpenMOSS ComfyUI README](https://github.com/OpenMOSS/MOSS-Image/blob/main/comfyui/README.md), [MOSS-Image prompting guide](https://huggingface.co/blog/showmakerai/moss-image-prompting-guide), [MOSS-Image prompt guide](https://mossimageai.store/prompt-guide).
