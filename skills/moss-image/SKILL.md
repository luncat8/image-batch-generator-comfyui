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

`image_moss_image_t2i.json` runs `moss_image_sft_int8_convrot` with the `qwen3.5_9b` encoder (`type: moss_image`), `flux2-vae_small`, a ResolutionSelector defaulting to 3:2 at 1.5 MP, and an optional Skip Layer Guidance node (`18:15`, `single_layers` = 22) reached through the model switch `18:24`.

| Setting | Value | Note |
| --- | --- | --- |
| Steps | 25 | Templates. The official Base settings are 50 steps at CFG 3 with `euler` for the fully-cooked look. |
| CFG | 2.5 | Templates. On Base, official range is 3.0–6.0: keep 3.0 for a long caption, raise toward 6 for a short one with the expander off. |
| Sampler | `er_sde` | Base's official sampler is `euler` at 50 steps. |
| SLG | skip layer 22 | Off by default. Enable with `--set 18:24.switch=true`; it costs another model pass per step. |
| Size | ResolutionSelector, sides divisible by 16 | `--size 1536x1024`, `--aspect`, `--megapixels`. |
| Expander | on by default | Same switch as the refiner slot: `--no-refine` keeps the wording. |

- **Sentences for text and layout, tags only for booru-style art.** Tag order the model's guide suggests is quality, score, meta, year, character, series, artist, general — but for anything with copy or a designed layout, prose is clearly better.

Sources: [ComfyUI MOSS-Image tutorial](https://docs.comfy.org/tutorials/image/moss-image/moss-image), [OpenMOSS ComfyUI README](https://github.com/OpenMOSS/MOSS-Image/blob/main/comfyui/README.md), [MOSS-Image prompting guide](https://huggingface.co/blog/showmakerai/moss-image-prompting-guide), [MOSS-Image prompt guide](https://mossimageai.store/prompt-guide).
