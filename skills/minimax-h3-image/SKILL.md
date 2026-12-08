---
name: minimax-h3-image
description: Write MiniMax-H3-Image text-to-image and reference-edit prompts for the ComfyUI template.
---

# MiniMax-H3-Image prompt writing

MiniMax-H3-Image is an open-weights 33.1B diffusion transformer, distilled to a 6-step sampler with no CFG. Native output is about 16 MP, and one checkpoint handles both text to image and prompt-driven editing.

- **Describe the finished image, not the request.** Name what the image is for (poster, product shot, UI mockup), then the layout, the subjects and what they are doing, then the visual style, then the words on it. A one-line brief is enough because the template's expander rewrites it — but a complete description survives a switched-off expander.
- **Task before style; layout before detail.** State the number of subjects, their positions, the viewpoint and the empty space. For dense layouts, name the regions first (`a title across the top; below it, a photo on the left and three short paragraphs on the right`) and fill each one.
- **Style through visible detail.** Write colour, material, light and texture — "soft side light, brushed-metal reflections, generous white space" — not "premium" or "high-end".
- **Quote every word that appears.** Give the exact string, its position, its size hierarchy and its line breaks. When the copy is yours to write, write the actual words, not a placeholder. If nothing should be written on the image, add a sentence saying so: `The image contains no text, letters or numbers.`
- **Name reference images.** In the ComfyUI template, references are addressed as `<Picture 1>`, `<Picture 2>`, ... in upload order. Say what each one contributes, what must stay consistent and what may change, then separate what changes from what stays.
- **Edits change one thing.** Locate the target by position or feature, describe the result and how far the change reaches, then name what is preserved: `the cup on the left becomes blue; its shape, material, position and size stay the same`. Write "the woman in the red coat", not "her".

## Graph and settings

`image_minimax_h3_image_t2i.json` is the ComfyUI template `MiniMax-H3-Image: Text to Image` (**0.45.0+**, template pack 0.11.104+) saved in API format. `##prompt` sits on the user text node (`23:24`); the graph's own expander rewrites it and its `JsonExtractString` picks `expanded_caption` back out. `--no-refine` flips the If/Else at `23:22` and sends the caption verbatim. The queue patches prompt, seed, ResolutionSelector and the Save Image prefix, and nothing else. The Pika H3 Flex video graph is separate (`video_minimax_pika_h3_flex_t2v_api`).

| Setting | Value | Note |
| --- | --- | --- |
| Steps | 6 | Distilled; the templates carry no negative prompt because guidance is 1. |
| CFG | 1 | No classifier-free guidance pass. Everything you want to avoid belongs in the positive prompt. |
| Resolution | ResolutionSelector: aspect ratio + megapixels | The template opens at 16 MP (4096 × 4096 at 1:1). Drop to about 4 MP on a small GPU. Sides are multiples of 32. `--size`, `--aspect` and `--megapixels` patch it. |
| Prompt expander | TextGenerate before the sampler | On by default. Turn it off (`--no-refine`, or a `*For:*` block) when exact wording, quoted copy or JSON must reach the model unchanged. |
| References | 1–16 images on the template | Refer to them as `<Picture N>`; the direct API supports 16, the web product 4. |

- **Long prompts are cheap; wrong layout is not.** Re-check the two requirements that matter most (is the subject right, is the text space usable) before polishing texture.
- **Give whitespace a number.** "Generous margins" gets ignored; "the headline occupies the central 70 percent of the width" does not.

Sources: [official MiniMax-H3-Image prompt skill](https://github.com/MiniMax-AI/MiniMax-H3-Image/blob/main/skills/h3-image-prompt-writing/SKILL.md), [ComfyUI tutorial](https://docs.comfy.org/tutorials/image/minimax/minimax-h3-image), [MiniMax H3 Image prompt tests](https://www.eachlabs.ai/blog/minimax-h3-image-prompts), [step-by-step guide](https://huggingface.co/blog/ai-shu/minimax-h3-image-step-by-step).
