---
name: seamless-textures
description: Write prompts and pick graphs for seamless, tileable game textures (fabric, ground, rinds, materials).
---

# Seamless texture prompt writing

A diffusion model composes pictures; a texture has to survive being repeated. Writing `seamless` in the prompt only biases the model. Tiling is a property of the graph (circular decoding, latent rolling) or of a post-pass, never of the sentence alone.

## Bundled graph

`workflows/image_z_image_turbo_seamless_t2i.json` is Z-Image Turbo (8-step distilled) plus two nodes from [ComfyUI-Universal-Seamless-Tiles](https://github.com/OliverCrosby/ComfyUI-Universal-Seamless-Tiles):

- `SeamlessTileModelDiT` rolls the latent by a per-step offset during sampling, so no fixed seam can form. It works on DiT/transformer models, where the old "every Conv2d gets circular padding" trick has nothing to grab.
- `MakeCircularVAEDiT` makes the VAE decode wrap at the edges.

Install the custom node pack before queuing this graph (ComfyUI Manager, or clone it into `custom_nodes`). Both nodes must use the same `tiling` mode; the graph ships `enable` (both axes). The tiling seed only decides the roll pattern — the sampler seed still owns the image.

- **Steps: 16, not 8.** Latent rolling averages across steps, so few-step turbo models need more steps for tight seams; expect a slightly softer result than a native z-image render.
- **Square tiles.** 1:1 at 1 MP (`--aspect 1:1 --megapixels 1.0`) is the default for a reason: game materials are usually square, and the ResolutionSelector rounds sides to multiples of 16.
- **No pack?** Generate with `image_z_image_turbo` (or `image_qwen_image_2_1_t2i` for fine detail) and fix the edges afterwards — that costs a second graph, not a new prompt.
- **Any model, not just Z-Image.** Z-Image Turbo is the fastest honest choice here; Krea 2, Qwen-Image 2.1, MOSS-Image and Flux-class models use the same two nodes. The pack's own tests cover SDXL, Flux and Wan, so check the first tiles at 3×3 before batching a new model. SDXL/Flux U-Net paths can use [ComfyUI-seamless-tiling](https://github.com/spinagon/ComfyUI-seamless-tiling) circular decoding instead.

## MOSS-Image: two graphs

MOSS-Image composes material detail better than the turbo models, so it earns
its extra seconds on ground and surface packs:

- `image_moss_image_seamless_t2i` — MOSS-Image SFT, **30 steps** (`er_sde`,
  CFG 2.5), rolling + circular VAE. More steps than the Z-Image graph because
  latent rolling averages across them.
- `image_moss_image_tile_control_seamless` — the same seamless pass, then
  [ComfyUI-MOSS-LLLite](https://github.com/X-absurd/ComfyUI-MOSS-LLLite)'s
  **MOSS-LLLite V1** tile adapter (`MossLLLiteLoader` + `MossLLLiteApply`,
  `MOSS-LLLite-Tile-V1.safetensors` in `models/model_patches/`) re-synthesises
  the tile: the draft is the control `IMAGE`, re-encoded through the *same
  circular VAE*, and a second full-noise sampler runs the adapter at strength
  0.9. Why it stays tileable: the circular VAE's decoder is conv-only, so the
  draft tiles exactly, and the adapter is driven by it at full sigma. The
  adapter can still invent new edges, so judge the result tiled before trusting
  it. Raise strength toward 1.0 to hold the draft, lower it toward 0.6 for more
  invention; MOSS-Edit reference tokens are unsupported by these nodes.

`projects/textures-moss.json` is the queueable MOSS pack with the same twelve
materials (see its `prompts.md` for settings).

## Prompt recipe

1. **Describe the surface, never a scene.** No table, no floor with a horizon, no object sitting on the material. "Weathered oak planks with visible grain and small knots, top-down" — not "a wooden table".
2. **Fix the viewpoint.** `top-down overhead view` or `flat orthographic view, seen straight on`. Perspective is the most common reason a tile cannot repeat.
3. **Demand flat, even, shadowless light.** `even diffuse light, no directional or cast shadows, no specular highlight, flat albedo with no baked ambient occlusion`. Directional light reverses at the tile edge and fights the engine's lights.
4. **State the scale in real terms.** "about a 2 m square, roughly eight stones across", "planks about 15 cm wide", "fibres resolved at pixel level". Scale is the first thing that looks wrong when the tile is repeated.
5. **Spread the detail evenly.** `many small features of similar size, evenly distributed, no single focal point, no dominant object`. One lone crack or stone becomes a grid of identical cracks.
6. **Fill the frame.** `the texture fills the entire frame edge to edge`, `no border, no vignette, no text, no watermark`.
7. **Name the style once, at the end** — hand-painted, photographic, stylised low-saturation — after material and scale, not before.
8. **Keep long features out.** A branch or plank that runs off one edge must re-enter the opposite edge at the same place; the graph cannot infer that. Prefer features smaller than a third of the tile.

## Checking and finishing

- **Judge tiled, at 3×3.** A tile that looks fine alone can show a seam or a rhythm when repeated. `python3 tools/tile_check.py <tile.png>` writes `<tile>.3x3.png` and `<tile>.offset.png` (seams moved to the middle) and prints a seam ratio: the mean colour step across the wrap edge over the mean interior step. Near 1.0 is clean, past ~1.4 is a visible join, and a vignette shows up in the horizontal *and* vertical numbers at once. It is stdlib-only and returns non-zero when a tile fails, so it can gate a batch. In an image editor the same check is `Filter → Other → Offset` by half the width and height.
- **Post-fix when the seam persists.** [ComfyUI-MakeSeamlessTexture](https://github.com/SparknightLLC/ComfyUI-MakeSeamlessTexture) chains `SeamlessTexturePreProcessor` (pre-crop, lighting correction) into `SeamlessTextureRadialMask` (offset-and-blend with a radial mask) or `SeamlessTextureHalfShift`, and `SeamlessTextureTiledPreview` renders the 3×3 check with optional seam markers. WAS Node Suite's `Image Seamless Texture` does the older half-shift blend; it is unmaintained, so prefer the newer pack.
- **Seams from strong features cannot be blended away.** Regenerate with smaller, evenly spread detail instead of repainting the join.
- **A soft tile is a steps problem, not a prompt problem.** Rolling averages across steps, and a tile-control pass reshapes high-frequency texture; if the material reads mushy at 100 %, add steps (30–40 on MOSS, 16–20 on turbo) before touching the caption.
- **PBR next.** A tileable albedo is one map. Derive normal/height/roughness/metallic (Materialize, Blender bakes, or Ubisoft's research-licensed [CHORD](https://blog.comfy.org/p/ubisoft-open-sources-the-chord-model) pipeline), keep the albedo free of baked light, import albedo as sRGB and every other map as linear, and set wrap mode to repeat — a clamped seamless texture is not seamless.
- **Break repetition in-engine.** Even a perfect tile repeats visibly over a large surface: vary the tiling scale, add decals or blend a second detail texture, and upscale before you judge (upscaling can pull a seam apart).

## Ready-made prompts

`projects/textures/prompts.md` is a queueable pack built on this recipe: linen, rib knit and denim, forest floor, grass, sand and cobblestone for game maps, lemon and orange rind, oak planks, granite and brushed steel. Run it with:

```sh
python3 comfy_queue.py --project projects/textures.json --list
python3 comfy_queue.py --project projects/textures.json --wait
```

[`projects/textures-moss/`](../../projects/textures-moss/prompts.md) carries the
same material list written for MOSS-Image (constraints front-loaded, "no text,
no labels") and pairs with the two MOSS graphs above.

Sources: [Universal Seamless Tiles nodes](https://github.com/OliverCrosby/ComfyUI-Universal-Seamless-Tiles), [MOSS-Image Tile Control adapter (MOSS-LLLite V1)](https://huggingface.co/Xabsurd/MOSS-Image-Tile-Control), [ComfyUI-MOSS-LLLite nodes](https://github.com/X-absurd/ComfyUI-MOSS-LLLite), [Make Seamless Texture nodes](https://github.com/SparknightLLC/ComfyUI-MakeSeamlessTexture), [seamless PBR material steps](https://ai-game.dev/blog/ai-texture-generator-pbr-materials), [AI texture generation guide](https://aitexturegenerator.neocities.org/), [tileable texture troubleshooting](https://help.layer.ai/articles/8757349201-texture-seams), [Ubisoft CHORD for PBR](https://blog.comfy.org/p/ubisoft-open-sources-the-chord-model).
