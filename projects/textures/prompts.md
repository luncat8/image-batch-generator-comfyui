# Seamless texture prompts — game material pack

Twelve tileable material captions for `comfy_queue.py` / `gallery.py`, written
against the recipe in [`skills/seamless-textures/SKILL.md`](../../skills/seamless-textures/SKILL.md):
surface not scene, overhead or orthographic view, flat even shadowless light,
real-world scale, evenly spread detail, square tiles.

The default graph is `image_z_image_turbo_seamless_t2i`, which needs the
[ComfyUI-Universal-Seamless-Tiles](https://github.com/OliverCrosby/ComfyUI-Universal-Seamless-Tiles)
custom node pack for `SeamlessTileModelDiT` and `MakeCircularVAEDiT`. Without
it, run the same prompts through `image_z_image_turbo` (or
`image_qwen_image_2_1_t2i` for finer detail) and fix the edges afterwards with
ComfyUI-MakeSeamlessTexture. Whatever graph you use, check the first tile at
3 × 3 before queueing the rest.

```sh
python3 comfy_queue.py --project projects/textures.json --list
python3 comfy_queue.py --project projects/textures.json --situation fabric --wait
python3 comfy_queue.py --project projects/textures.json --workflow image_z_image_turbo --wait
python3 comfy_queue.py --project projects/textures.json --workflow moss_image_base --wait
```

The MOSS-Image variants of these materials live in
[`../textures-moss/prompts.md`](../textures-moss/prompts.md), which pairs with
`image_moss_image_tile_control_seamless` (MOSS-LLLite V1 tile adapter) and
`image_moss_image_seamless_t2i`.

## settings — Z-Image Turbo seamless

| | |
|---|---|
| Prompt | The paragraph below, verbatim. The graph has no expander; the wording is the prompt. |
| Size | **1024 × 1024** (1:1, 1 MP). Every caption carries `*Aspect: 1:1 · 1.0 MP*`. |
| Sampler | `res_multistep` · **16 steps** (up from the 8-step turbo default, for tighter seams) · CFG 1.0 · shift 3 |
| Tiling | `SeamlessTileModelDiT` + `MakeCircularVAEDiT`, both at `enable` |
| Negative | none — Z-Image samples at CFG 1, so exclusions must live in the prompt |
| Check | Repeat 3 × 3 before accepting a take; a tile that looks fine alone can still seam |

Shared notes:

- **One tile, one surface.** Do not ask for an object, a scene, a horizon or a
  light direction; those repeat as a grid.
- **Scale is part of the material.** Each caption names the real-world size the
  tile covers. If a floor looks too busy in-engine, the fix is more, smaller
  features in the tile — not a larger texture.
- **Albedo only.** No baked shadows or ambient occlusion: the engine lights the
  surface. Derive normal/roughness/height maps afterwards.
- **Upscale last.** Upscaling can pull the edges apart; re-check tiling after it.
- Anchor prompts in `*For:*` blocks only if a caption has to be reworded per
  model; as written, every caption is model-neutral prose.

### 1 · fabric · linen → `fabric/linen-weave.png`
> Seamless tileable material texture: undyed natural linen cloth in warm oatmeal beige, photographed flat from directly overhead. Straight warp and weft threads cross in a visible plain weave with occasional thicker slubs, soft fibre fuzz and slight irregularity in the yarn. The cloth fills the entire frame edge to edge with evenly spread detail and no single focal point. Even diffuse light from straight above keeps the colour flat and shadowless across the whole tile. About a 20 cm square of cloth, with individual fibres resolved at pixel level; no folds, no border, no vignette, no text.

*Aspect: 1:1 · 1.0 MP.*

### 2 · fabric · wool → `fabric/wool-rib-knit.png`
> Seamless tileable material texture: thick heather-grey wool rib knit, photographed flat from directly overhead. Evenly spaced vertical ribs of twisted two-ply yarn run the full height of the frame, each stitch clearly separated, with a soft halo of bloomed fibres and a few tiny pills. The knit fills the frame edge to edge with detail repeated at a consistent scale, no single focal point. Flat, even, shadowless light shows the yarn texture without direction. About a 15 cm square of fabric; no border, no vignette, no text.

*Aspect: 1:1 · 1.0 MP.*

### 3 · fabric · denim → `fabric/denim-twill.png`
> Seamless tileable material texture: mid-weight indigo denim, photographed flat from directly overhead. A clear diagonal twill runs across the whole frame, indigo warp threads over pale undyed weft, with a light even fade over the cloth and fine broken fibre texture. Detail is spread evenly with no focal point. Flat diffuse light from above keeps the weave legible and shadowless. About a 25 cm square of fabric; no seams, no rivets, no belt loops, no border, no text.

*Aspect: 1:1 · 1.0 MP.*

### 4 · ground · forest → `ground/forest-floor.png`
> Seamless tileable ground texture for a game map: damp forest floor seen straight down from above. A dense, even mix of brown leaf litter, pine needles, dark loam, patches of moss and a few small ferns and twigs, all roughly the same small size and distributed without a focal point. The surface fills the frame edge to edge. Flat, overcast, shadowless light; no horizon, no perspective. About a 2 m square of forest floor; no large log, no path, no border, no text.

*Aspect: 1:1 · 1.0 MP.*

### 5 · ground · grass → `ground/grass-meadow.png`
> Seamless tileable ground texture: a healthy meadow of short grass, seen straight down from above. Individual blades in several greens cross at varied angles, with a few clover leaves and small dry stems spread evenly across the whole frame, no clump and no focal point. Flat, even daylight with no cast shadows and no directional glow. About a 1.5 m square of turf; the grass fills the frame edge to edge, no horizon, no flowers in the foreground, no border, no text.

*Aspect: 1:1 · 1.0 MP.*

### 6 · ground · sand → `ground/sand-ripples.png`
> Seamless tileable ground texture: fine desert sand seen straight down from above. Gentle wind ripples of even amplitude run across the whole frame in a soft irregular pattern, with scattered coarse grains and tiny pebbles at a consistent scale and no single focal point. Warm pale ochre colour, matte, unshadowed. Flat, even, diffuse light. About a 2 m square of sand; no footprint, no dune crest, no horizon, no border, no text.

*Aspect: 1:1 · 1.0 MP.*

### 7 · ground · cobblestone → `ground/cobblestone.png`
> Seamless tileable ground texture: an old cobblestone street seen straight down from above. Rounded grey stones of similar size, roughly eight across the frame, set in dark mortar with moss and fine grit in the joints, wear spread evenly and no single stone as a focal point. Flat, even, shadowless light so the joints stay readable. About a 2 m square of paving; stones run off every edge at the same scale, no puddle, no border, no text.

*Aspect: 1:1 · 1.0 MP.*

### 8 · peel · lemon → `peel/lemon-rind.png`
> Seamless tileable material texture: the rind of a lemon filling the entire frame, flat macro view from directly overhead. Bright yellow peel with dense dimpled oil glands, fine pores and a light waxy sheen, evenly detailed across the whole surface with no focal point and no fruit silhouette. Soft, flat, even light without a highlight hotspot. About a 4 cm square of peel; no stem, no segment, no cut edge, no border, no text.

*Aspect: 1:1 · 1.0 MP.*

### 9 · peel · orange → `peel/orange-rind.png`
> Seamless tileable material texture: the rind of an orange filling the entire frame, flat macro view from directly overhead. Deep orange peel with a fine network of pores and shallow dimples, slightly matte, evenly detailed across the whole surface with no focal point and no round fruit outline. Flat, even, shadowless light. About a 4 cm square of peel; no stem, no navel, no segment, no cut edge, no border, no text.

*Aspect: 1:1 · 1.0 MP.*

### 10 · surface · oak → `surface/oak-planks.png`
> Seamless tileable material texture: weathered oak floorboards seen straight down from above. Six to eight planks of even width run horizontally across the frame, with visible grain, a few small tight knots and fine hairline cracks spread evenly, no plank and no knot as a focal point. Warm brown, lightly worn edges, matte oiled finish. Flat, even, shadowless light. About a 2 m square of floor; the plank pattern fills the frame edge to edge, no nails, no border, no text.

*Aspect: 1:1 · 1.0 MP.*

### 11 · surface · granite → `surface/weathered-granite.png`
> Seamless tileable material texture: weathered grey granite seen straight down from above. A coarse even mix of mica, quartz and feldspar grains with subtle pitting and light surface staining distributed without a focal point. Cool mid-grey with faint warm flecks, dry matte finish. Flat, even, shadowless light. About a 1 m square of stone; the grain fills the frame edge to edge, no crack running across the tile, no border, no text.

*Aspect: 1:1 · 1.0 MP.*

### 12 · surface · steel → `surface/brushed-steel.png`
> Seamless tileable material texture: brushed stainless steel seen straight on. Fine horizontal brush lines of even density run across the whole frame with tiny scratches and slight tonal variation spread evenly, no focal point and no specular hotspot. Neutral cold grey, satin finish, very low contrast. Flat, even, diffuse light that avoids reflections of the room. About a 50 cm square of sheet metal; the surface fills the frame edge to edge, no weld, no rivet, no border, no text.

*Aspect: 1:1 · 1.0 MP.*
