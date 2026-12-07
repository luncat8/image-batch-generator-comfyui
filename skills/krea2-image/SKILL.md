---
name: krea2-image
description: Write Krea 2 Turbo/Raw prompts and settings for the bundled ComfyUI text-to-image graph.
---

# Krea 2 prompt writing

- **Write prose, subject first.** Krea 2's encoder is Qwen3-VL 4B, a language model, not CLIP. Full sentences beat tag piles, and whatever comes first reads as the subject: lead with the thing the picture is about, then action, camera, environment, light, materials, mood. A long prompt is fine; 5–20 words is enough to explore.
- **Order carries emphasis.** The subject block should be the longest part. If the style paragraph is longer than the subject description, the render looks great and is about nothing.
- **Realism comes from a photographic setup.** Name the camera or lens, the light direction and quality, and the material: "85 mm, low side light raking across brushed aluminium". Stacking `ultra realistic, 8k, masterpiece` does little; Krea is trained against that look.
- **Say what you want, not what you don't.** Turbo samples at CFG 1.0, so the negative branch is never evaluated and "no hat" / "without a beard" are unreliable. Describe the positive target instead: `natural skin texture with visible pores`, not `no plastic skin`.
- **Keep on-image text short and quoted.** `a neon sign reading "OPEN LATE"` works; longer strings degrade. There is no weighting syntax in the model, and no negative prompt.
- **Use the refiner deliberately.** The bundled graph runs an optional TextGenerate expander in front of the encoder (the `Refine Prompt?` switch). It is good for one-line briefs and bad when wording or JSON must survive verbatim: pass `--no-refine`, or give the item its own `*For: image_krea2_turbo_t2i_int8*` block, which also skips the refiner.
- **Compare at one size and one seed.** Reuse them when swapping styles, so the change you see is the prompt.

## Bundled graph settings

`image_krea2_turbo_t2i_int8.json` exports Krea 2 Turbo (int8) with 8 steps, CFG 1.0, `euler` / `simple`, a ResolutionSelector defaulting to 3:2 at 1.5 MP, `qwen3vl_4b_fp8_scaled` as the text encoder and `qwen_image_vae`.

| Setting | Value | Note |
| --- | --- | --- |
| Steps | 8 | Turbo is distilled to 8. Extra steps on a Turbo finetune grow noisier, not cleaner. |
| CFG | 1.0 | The official CLI says 0.0; a literal 0.0 in a ComfyUI KSampler produces pure unconditional output and breaks the image. Above ~1.5 it oversaturates. |
| Sampler / scheduler | `euler` / `simple` | `euler` / `beta` is the other default; `beta` adds fine texture (folds, hair, fur), `simple` gives flatter fills. |
| Size | native 2048, minimum 1024, sides divisible by 16 | Generate at the native size where possible; avoid 1024-then-upscale. The graph's ResolutionSelector takes `--aspect` and `--megapixels`. |
| Text encoder / VAE | `qwen3vl_4b`, `qwen_image_vae` | If colour or fine texture looks subtly wrong, check the VAE first. |

- **Turbo is not Raw.** Raw is the undistilled base model: Krea's own reference settings are 52 steps at CFG 3.5 with a real negative prompt. It needs its own exported graph and settings; the bundled star is Turbo.
- **Prompt weighting is an add-on.** Per-token weights like `(fog:0.4)` come from the `Krea2PromptWeight` node (ComfyUI-KJNodes), not from the model, and the node must patch both the model and the conditioning. The bundled graph has no such node, so do not put weights in its prompts expecting an effect.
- **A reference image outranks adjectives.** Krea's encoder is a vision model; with a style-reference graph an attached picture supplies identity and outfit while the prompt covers scene and light. The bundled graph is text-only.

Sources: [Krea 2 prompting skill (rakshazi)](https://github.com/rakshazi/krea2-prompting/blob/main/SKILL.md), [Krea 2 style guide](https://stable-diffusion-art.com/krea-2-style-guide/), [Krea2 prompting guide gist](https://gist.github.com/cicalooo/6d26f1d4d54f6d05e87e6fde94b703b7), [ComfyUI-Nodes-and-Workflows Krea-2 notes](https://huggingface.co/lvladikov/ComfyUI-Nodes-and-Workflows/blob/main/Krea-2/README.md).
