# Projects

Each project is a JSON file plus its prompt pack(s):

```text
projects/
  <game>.json        # discovered automatically; see fields below
  <game>/prompts.md  # the caption pack(s)
```

## Project JSON fields

| key | meaning |
| --- | --- |
| `name` | display name (also the ComfyUI output prefix) |
| `prompts` | prompt Markdown files, relative to the JSON |
| `workflows` | workflow directory (usually `../workflows`) |
| `output` | render output directory, relative to the JSON |
| `gallery_output` | where the gallery looks for renders (default: `output`) |
| `prefix` | ComfyUI filename prefix |
| `default_workflow` | workflow stem used without `--workflow` |
| `category_sizes` | optional `{category: [aspect_ratio, megapixels]}` map |

Required: `name`, `prompts`, `workflows`, `output`. Any other JSON in the
directory (ComfyUI graphs) is ignored for project discovery.

Create a skeleton with `python3 new_project.py <name>`.

## Caption Markdown format

One caption per `### ` heading:

```markdown
### 1 · space · rocky moon → `photos/space/rock.jpg`
> The prompt text, one or more quoted paragraphs.

*Style: clean 2D digital illustration, soft gradients.*
*Aspect: 16:9 · 1.5 MP.*
```

- The heading is `### N · <category> · <title> → \`<target>\``. The `N` is
  just an index; `<category>` groups renders under `output/<game>/<category>/`.
- The `→` target is where the render is saved. A leading `photos/` is
  stripped, so `photos/space/rock.jpg` lands in
  `output/<game>/space/rock.jpg`. Other relative paths are kept as-is.
- Prompt text is the quoted lines (`> ...`). **Multiple quoted paragraphs**
  produce `rock.jpg`, `rock-2.jpg`, … (one file per paragraph) — used by
  career/video captions.
- `*Style:*` and `*Aspect:*` lines are optional metadata. Valid aspect
  ratios: `1:1`, `2:3`, `3:2`, `3:4`, `4:3`, `9:16`, `16:9`, `21:9`.
  A caption without them gets the project's `category_sizes` for its
  category, else `3:2` at 1.5 MP.

## Song prompt cards

Markdown cards can target the lyrics-capable YuE2 and ACE Music Flash audio
workflows by adding a dedicated lyrics anchor. The normal quoted prompt is the
music style (YuE2) or caption (ACE); lyrics are kept separate:

```markdown
### 1 · songs · First light → `songs/first-light.opus`
> Warm indie folk ballad with an intimate alto vocal, fingerpicked acoustic guitar,
> soft cello, a slow 6/8 pulse, and a gradual lift into a layered final chorus.
*Lyrics:*
> [Verse 1]
> The morning opens slowly
> Gold along the window frame
>
> [Chorus]
> We will find our way to morning
> We will learn to start again
```

- `*Lyrics:*` marks the card as a song and is followed by quoted lyric lines.
  Preserve section labels and line breaks; the lyrics anchor is separate from
  fallback or `*For:*` music-prompt text. The gallery's `+ song` action creates
  the anchor and exposes a dedicated Lyrics field in the inline editor.
- Song cards run only through audio workflows that accept lyrics (YuE2 and ACE
  Music Flash); Stable Audio does not accept this card type, so its lyrics are
  never silently discarded.
- Every song card's **Copy prompt + skill** button (card footer, and beside
  the Lyrics field in the editor) copies one LLM message containing the
  current music prompt, the source lyrics, and the whole songwriting skill.
  Paste it to an LLM, then use the editor's **Paste LLM result** to write
  the answer's `MUSIC PROMPT` and `FORMATTED LYRICS` sections into the
  fields, and queue the song. See
  [`skills/songwriting/SKILL.md`](../skills/songwriting/SKILL.md).

## Shipping the renders back to a game repo

The renders land in `output/<game>/` (git-ignored here). Copy the chosen
files into the game repo's image folder — e.g.
`gravity-trajectory/photos/space/` — or point the project's `output`
directly at the game repo if you prefer a live link.

## One item, different prompts for different models

Use `*ID:*` to make an item independent of its heading, filename, and prompt
text. Use lowercase IDs with hyphens or underscores, unique across the project.
Keep the ID when moving or editing an item; give genuinely different assets
new IDs. Legacy packs without IDs work as before.

```markdown
### 1 · art · Moon outpost → `art/moon-outpost.jpg`
*ID: moon-outpost*
> A moon outpost at dawn.

*For: image_sd15_booru*
> moon, lunar outpost, dawn, wide shot, rim lighting

*For: image_moss_image_t2i*
> A low camera looks across the crater as the first light catches the outpost windows.

*For: image_custom_json*
> {
>   "subject": "lunar outpost",
>   "lighting": "dawn"
> }
```

- The workflow names are **installed API JSON filename stems**, not checkpoint
  filenames. The SD1.5 and JSON stems above are illustrative; install suitable
  workflows or replace the stems with names in your project. Image workflows
  still need the `##prompt` input marker.
- Each `*For:*` starts a prompt block and marks the workflow(s) it was written
  for. List several stems separated by commas to share one block. Line breaks
  and indentation inside the block are preserved; JSON is passed as prompt
  text, not interpreted as workflow settings. This is a visual suggestion,
  never a compatibility lock.
- An optional untagged quote must come **before** the first `*For:*`. A run
  uses the exact workflow block when present, otherwise the untagged quote,
  then another authored block as generic text, then an optional workflow
  default. Defaults are stored separately in `prompt_defaults.json`, keyed by
  installed workflow stem. `prompt_templates.json` remains for starters used
  by **+ from template**.
- The gallery and batch CLI run every enabled prompt through every enabled
  text workflow by default (including image captions in video workflows and
  vice versa); workflow graph inputs not supplied by a prompt stay at their
  exported defaults. Audio prompts cross between supported audio workflows,
  using the matching model block when available. The small `◎` button on a
  prompt selects its suggested workflow(s); the same button beside a file in
  the Prompt files list selects the suggested workflow(s) for every prompt in
  that file. Selecting a prompt by clicking its caption or using the arrow keys
  highlights its prompt file and suggested workflows in the sidebar. You can still enable any other workflow. Workflow checkboxes are
  batch filters; **Reset workflow selection** enables all workflows again.
  ID-based renders are saved under
  `items/<id>/<workflow>/take-N.<ext>`; legacy filename outputs gain a
  `__<workflow>` suffix so the cross-product never overwrites another graph’s render.

## Workflow prompt defaults

`prompt_defaults.json` is an optional repository-level fallback map, separate
from `prompt_templates.json`. Add a workflow stem and default prompt text when
an item has no applicable text block:

```json
{
  "version": 1,
  "defaults": {
    "image_moss_image_t2i": "A detailed subject description, composed as a clear image prompt."
  }
}
```

An item-specific exact block or fallback always wins. If the file is missing or
its `defaults` map is empty, the workflow receives another authored prompt
block when available; otherwise that prompt/workflow pair is skipped.

## Editing prompts in the gallery

The prompt list toolbar appends a prompt to the chosen Markdown pack — and a
project without one is not a dead end: **+ prompt**, **+ song** and
**+ from template** create the pack from [`templates/`](../templates/)
(`prompts.md`, or `song.md` for **+ song**) and attach it to the project JSON,
so adding a prompt never requires creating a file first. **+ from template**
uses the selected model's starter from `prompt_templates.json`, keyed by
workflow stem; every bundled workflow ships one, and the JSON-shaped
`ideogram_4.6` starter is written as a `*For:*` block. If several checked
workflows have templates, the first matching workflow in the workflow list is
used; when none of them has one, an empty prompt is added instead of a refusal.
Add a template by adding its stem and prompt text to the JSON file.

Each card's **Edit prompt** opens an editor for its fallback or model-specific
block. The up/down buttons reorder complete entries within their prompt file
and update the Markdown numbering. **check all prompts** and **uncheck all**
change the individual prompt-card checkboxes; the existing prompt-file controls
in the sidebar remain separate. All changes are written to the Markdown pack
and checkbox state is saved in `state.toml`.

Use **Prompt files → Add prompt files…** to attach Markdown, audio JSON, or a
JavaScript prompt pack to the current project. The gallery saves a
link in the project JSON; it neither copies nor rewrites the prompt pack.
After editing a pack in your editor, click **Refresh** to reload it. JavaScript
packs are parsed directly in Python (top-level `const` arrays and
`module.exports`; no Node needed), so a plain `const stableAudioPrompts = [...;]`
file works as-is. If the project JSON cannot be written, attach the file to a
writable project instead.

Music Tree's composed `js/prompts.js` can be used directly, alongside its
flat `js/prompts/stable-audio.js` and `js/prompts/yue2.js` exports. A composed
entry carries `genre_id`, optional `sample_id` (defaults to `main`), and
`stable` / `yue2` / `ace` blocks. The composer computes that list in `publish()`, not
in a literal, so a read that finds the list empty pairs the sibling
`stable-audio.js` and `yue2.js` rows instead and says so on the console.
Runtime code in these files — the guarded `module.exports` one-liner, object
methods, `require()` calls — is skipped, never a parse error. Stable Audio reads `text`, `seconds`, and optional
`steps` (default 8); YuE2 reads `style` and optional `lyrics` (default empty);
ACE Music Flash reads `caption`, optional `lyrics` (default empty) and optional
`duration` in seconds (0-600; `seconds` accepted as an alias), with caption +
lyrics limited to 4,096 characters together. See
[`skills/ace-music-flash/SKILL.md`](../skills/ace-music-flash/SKILL.md).
Each model uses only its own block, so the same `--seed` and `--variants`
compare matching genre/sample takes without reusing mismatched prompt text.

Audio prompt packs for YuE2, ACE Music Flash and Stable Audio appear as cards and can be queued
like visual prompts. When one genre/sample has model blocks, the gallery
shows one card with a model-prompt switch; it selects the matching prompt and
workflow for queueing. Gravity cue packs default to Stable Audio; to try the
same prompts in YuE2 or ACE Music Flash, uncheck Stable Audio and check that
workflow. The cue text goes into **Style**/**Caption**, **Lyrics** is left
blank (which ACE reads as an instrumental), and YuE2/ACE use their own
duration and sampler defaults instead of the cue's `seconds` and `steps`.

Click **Play** on a take to preview it in place, and click the same button
(**Stop**) to end playback. Playing a different take stops the previous one.
Install FFmpeg with `ffplay` on `PATH` to enable preview; the gallery does not
open an external player. Collected takes show their checkpoint and seed when
sidecar metadata is present. Audio collected by the CLI appears when the
gallery uses the same output folder and contains the matching prompt pack.
