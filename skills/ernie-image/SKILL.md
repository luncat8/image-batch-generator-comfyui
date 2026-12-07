---
name: ernie-image
description: Write ERNIE-Image and ERNIE-Image-Turbo prompts with reliable in-image text and layouts.
---

# ERNIE-Image prompt writing

ERNIE-Image is Baidu's open-weights 8B single-stream DiT (Apache 2.0) with a separate ~3B prompt enhancer. It is built for instruction following and for rendering legible text in designed images, and it accepts prompts in English, Chinese and other languages.

- **Describe the image, then its parts.** One to three flowing paragraphs: what the image is, the medium and style, the main subject and action, the layout, the light and colour, and the exact copy. It follows placement instructions well, so say where each element sits.
- **Quote every word to render, and only those words.** `a poster with the title 'ECLIPSE' in bold white serif at the top, tagline 'The truth has two sides' in smaller italic text at the bottom`. Quoted text is treated as content; unquoted text is where drift starts.
- **Keep lines short.** Under roughly 15–20 characters per line renders most accurately. Split longer copy into separate labelled elements (headline, subtitle, body) instead of one long sentence.
- **Describe type in words, not font names.** "bold condensed sans-serif capitals", "hand-painted script", "monospace terminal" — font names are unreliable.
- **Turn the prompt enhancer off for exact copy.** The enhancer (and any LLM rewrite) can paraphrase quoted strings and shift art direction. In the ComfyUI template, switch the pre-sampler text-generation step off; with `comfy_queue.py` that is `--no-refine` or a `*For:*` block. It is worth leaving on for idea-stage prompts.
- **There is no negative prompt.** Neither ERNIE-Image nor Turbo takes one, so state exclusions in the positive prompt ("the image contains no text") and keep the request positive.
- **Multilingual copy stays verbatim.** Write the literal characters in their own language, inside quotes. Benchmarks favour English; test Chinese/other scripts at full size before shipping a design.

## Graph and settings

There is **no bundled ERNIE workflow** in `workflows/`. Load the official ComfyUI template (`ERNIE-Image: Text to Image`, or the Turbo variant), save it with **Save (API format)** into `workflows/`, and put the `##prompt` marker in the positive prompt's text node. The queue patches prompt, seed, ResolutionSelector and the Save Image prefix.

| Setting | Value | Note |
| --- | --- | --- |
| Steps | 50 | The base model is tuned for 50; Turbo is distilled to 8 NFEs. |
| Guidance | 4.0 | Default. Values above ~8 oversaturate and go rigid. |
| Prompt enhancer | on by default in the template | Off for verbatim text, exact briefs and fixed-seed iteration. |
| Resolution | 1024×1024, 1264×848, 848×1264, 1376×768, 768×1376, 896×1200, 1200×896 | Presets from the model card; `--size` bypasses the ResolutionSelector. Sides divisible by 16. |
| Negative | none | Turbo and base ignore it; do not design prompts around one. |

- **Text-heavy work at 2K.** Posters and infographics look cleaner above 1 MP; render at the delivery size rather than upscaling.

Sources: [diffusers ErnieImagePipeline docs](https://github.com/huggingface/diffusers/blob/main/docs/source/en/api/pipelines/ernie_image.md), [ERNIE Image overview](https://ernie-image.co/), [prompting guide](https://www.ernieimage.app/how-to-use-ernie-image), [Scenario essentials](https://help.scenario.com/articles/4046214036-ernie-image-the-essentials).
