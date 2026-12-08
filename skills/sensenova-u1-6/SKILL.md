---
name: sensenova-u1-6
description: Write SenseNova U1.6 prompts for dense layouts, in-image text, portraits and edits.
---

# SenseNova U1.6 prompt writing

SenseNova U1.6 is SenseTime's 8B unified multimodal model: understanding and generation share one backbone, so the same model reads a prompt or a source image and returns the result. It targets posters, infographics, character illustration and portraits, and it can review its own draft before returning it.

- **Write the long description.** The authors warn that short prompts give "conventional" results. Describe the image type, the subject, the layout in reading order, the materials and light, and every word that must appear.
- **Quote every word that should be rendered**, in its own language, with punctuation and capitalisation as given. Text you do not spell out may be invented. Keep small captions short and skip tiny explanatory lines: dense small type is where the model slips, while headings usually hold.
- **Describe the layout.** "Large title across the top", "three numbered points stacked vertically", "footer line" — placement instructions are followed, and they keep the hierarchy stable when you regenerate.
- **Name the camera for photography.** Film stocks and lenses ("Kodak Portra 400, 85 mm") push skin and grain toward the natural end far more than "photorealistic" does.
- **Use the self-correction pipeline for text-heavy work.** The template's generate → critique → refine loop (up to five passes) checks the draft against the prompt for garbled letters and wrong numbering. It costs another sampling run per pass; leave it off for plain portraits and scenes.
- **Keep prompt expansion off when copy is fixed.** The template's PE step rewrites the brief with a Qwen-Image 2.1-style encoder; quote the copy even with PE on, and disable it (`--no-refine`, or a `*For:*` block) when the wording must survive exactly.
- **Finish with one check.** Read every character of every rendered string at full size before accepting a take; correct one quoted string rather than rewriting the whole prompt.

## Graph and settings

`image_sensenova_u16_t2i.json` is the ComfyUI template `SenseNova U1.6: Text to Image` (**0.46.0+**; native nodes `SenseNovaConditioning`, `SenseNovaInterleaveDecode`, plus the loop/list primitives) saved in API format, with `##prompt` on the user text node (`64`). It boots at 4 MP / 16:9 with the 8-step LoRA off (`Boolean (Self-Correction)` on, PE on); the queue patches the prompt, `--aspect`/`--megapixels` and the seed (`7`, which feeds both passes and the per-iteration addend). `--no-refine` flips `60` and drops the PE rewrite. Steps and CFG are switch-wired, so use `--set 35.value=8 --set 34.value=true` (turbo) instead of `--steps`/`--cfg`.

| Setting | Value | Note |
| --- | --- | --- |
| Model | `sensenova_u1.6_8b_mot_int8_convrot.safetensors` (checkpoints) | ~17.6 GB int8, ~35 GB bf16. 24 GB GPU is the official recommendation. |
| Speed mode | 8-step LoRA, CFG 1.0 | Turbo mode. Turn the LoRA off for maximum text fidelity and detail. |
| Quality mode | 50 steps, CFG 4.0 | No LoRA. Matches the official reference settings. |
| Size | 4 MP default at 4:3 | The template's ResolutionSelector takes 1:1 through 21:9 presets; ratios 1:3–3:1, sides in multiples of 32. Trained at 2048×2048. |
| Self-correction | optional loop | Best for infographics, charts and step diagrams; every pass is another sampling run. |

- **Aspect and megapixels are graph parameters.** Prompt text cannot set them, and mentioning `3:4` or `1024x1024` inside the prompt only adds noise — use `--aspect`, `--megapixels` or the ResolutionSelector.
- **Edits change one thing.** In the edit template, give one clear instruction, name the details that must be preserved (face, pose, background), and repaint as little as possible.

Sources: [ComfyUI SenseNova U1.6 tutorial](https://docs.comfy.org/tutorials/image/sensenova/sensenova-u1-6), [ComfyUI setup and file notes](https://freakyjolly.com/sensenova-u1-6/), [SenseNova U1.6 model notes](https://nanobananana.com/models/sensenova-u1-6), [text-to-image workflow page](https://comfy.org/hub/workflows/sensenova-u1-6-text-to-image/).
