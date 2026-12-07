---
name: qwen-image-2-1
description: Write Qwen-Image 2.1 text-to-image and edit prompts for the bundled ComfyUI graph.
---

# Qwen-Image 2.1 prompt writing

Qwen-Image 2.1 is Alibaba's open-weight image model: a compact MMDiT (~7B) that generates natively at 2K, outputs RGBA with a real alpha channel, and handles both generation and editing from one checkpoint. Its encoder is Qwen3-VL 8B, so it reads sentences rather than tags.

- **Use the five slots, in order.** Artifact type ("a letterpress poster", "a studio product photograph") → subject and scene in complete sentences → every text string, quoted and placed → typography and colour for each string → camera, light and finish. Naming the artifact is the highest-value phrase: it tells the model which layout grammar to use.
- **Quote text exactly and say where it sits.** One pair of quotes per string, with position, relative size and lettering style. Spelling, capitalisation and punctuation inside the quotes are what gets rendered; type the capitals you want.
- **Say what the composition is.** "A single horizontal row" or "headline across the top, product centred below" stops the model inventing a collage. For grids, give rows and columns as numbers.
- **Keep prose in the positive prompt and use the negative prompt sparingly.** `TextEncodeQwenImage21` carries a real `negative_prompt`, so `blurry text, distorted, watermark` earns its place on text-heavy work. Do not paste a long generic ban list.
- **For edits, change one thing and protect the rest.** Name only what changes, then list what must survive (composition, lighting, faces, background). Avoid pronouns: "the woman in the red coat", not "her". In the ComfyUI edit template, references are addressed as `<image1>`, `<image2>`, ....
- **The PE pass is optional.** The bundled graph carries a Qwen-Image-2.1 prompt-enhancement step (`459:471`) but ships it off, because it needs a second 9B encoder (`qwen3.5_9b_qwen_image_2.1_pe_t2i...`). Enable it with `--set 459:474.switch=true` for short briefs; leave it off for exact copy or JSON. Gallery batches always skip it.
- **Skip the quality suffix on flat work.** Qwen's reference implementation appends "Ultra HD, 4K, cinematic composition" to English prompts. It is free improvement on photography and can drag flat graphic or print work toward unwanted depth of field.

## Bundled graph settings

`image_qwen_image_2_1_t2i.json` is the official Comfy-Org benchmark graph: `qwen_image_2.1_int8_convrot`, `qwen3vl_8b_int8_convrot` (`type: qwen_image`), `qwen_image_2.1_vae_bf16`, `TextEncodeQwenImage21`, the experimental `QwenImage21Cache`, and a ResolutionSelector.

| Setting | Value | Note |
| --- | --- | --- |
| Steps / CFG | 25 / 1 | The shipped benchmark settings. CFG 1 means the negative branch is inert: the negative prompt matters when you raise CFG or use a graph that samples with guidance. |
| Sampler | `euler` / `simple` | |
| Cache | `QwenImage21Cache`, device `auto`, dtype `default` | Tunes KV caching; `int8` roughly halves the cache at near-bf16 accuracy. |
| Size | ResolutionSelector, multiples of 8 in this graph | Native 2K is available; reference images want sides in multiples of 32. Use `--aspect` / `--megapixels` / `--size`. |
| Negative | `TextEncodeQwenImage21.negative_prompt` | `--negative` writes it directly. Empty means one space in Qwen's own reference code, not a blank list. |
| Alpha | RGBA output | Useful for sprites, logos and cutouts; SaveImageAdvanced keeps the PNG options. |

- **Prompt length has a ceiling.** Long prompts dilute later clauses: when adding more stops improving the render, cut instead.
- **Glyph quality is quantization-sensitive.** If quoted text comes out malformed, re-test at a lighter quantization before rewriting the prompt.

Sources: [Qwen-Image 2.1 on Comfy](https://comfy.org/qwen-image-2.1/), [TextEncodeQwenImage21 node docs](https://docs.comfy.org/built-in-nodes/TextEncodeQwenImage21), [Qwen image prompt guide](https://www.dreampixelforge.com/blog/qwen-image-prompts), [Qwen-Image prompting notes](https://www.promptzone.com/tara_salas/prompting-qwen-image-structure-text-and-quantization-3olm), [Qwen Image 2 tips](https://fal.ai/learn/tools/how-to-use-qwen-image-2).
