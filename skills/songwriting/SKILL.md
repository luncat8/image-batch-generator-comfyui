---
name: songwriting
description: Write and format lyrics plus a music prompt for vocal songs in YuE2 and ACE Music Flash.
---

# Songwriting for AI music generation

Use this skill for **songs with vocals and lyrics**. It is intentionally separate from instrumental and sound-effect guidance: the song prompt and the lyrics are distinct inputs, and the supplied words should remain the source of truth.

## Write the music prompt

Describe one coherent sound in a short, concrete paragraph: genre/subgenre, vocal character and language, groove or tempo, defining instruments, mood and energy arc, arrangement, and production. Put sonic directions here rather than between lyric lines. Avoid contradictory cues and reference-artist names. An English prompt with lyrics in the sung language is a dependable starting point.

## Format the lyrics

- Preserve the user's meaning, language, memorable phrases, and point of view. Do not invent verses or change the story unless asked.
- Add clear section labels, for example `[Verse 1]`, `[Pre-Chorus]`, `[Chorus]`, `[Verse 2]`, `[Bridge]`, `[Final Chorus]`, and `[Outro]`.
- Keep one sung phrase per line and a blank line between sections. Repeat chorus text wherever it should be sung; models do not reliably infer repeats from a note such as “repeat chorus.”
- Keep line lengths reasonably singable. Put ad-libs or backing vocals in parentheses. Use brief section notes only when they communicate an audible change, such as `[Chorus - Full Band, Stacked Harmonies]`.
- Keep non-sung explanations, production notes, and the overall arrangement out of the lyrics field.

## Return format for an LLM editing request

Return two clearly separated sections, with no surrounding commentary:

```text
MUSIC PROMPT
<concise sound description>

FORMATTED LYRICS
<section tags and lyrics; preserve the supplied words>
```

If no lyrics were supplied, return only `MUSIC PROMPT`. A blank lyrics field is useful for instrumental use, but this skill does not prescribe instrumental prompts.

## Model notes

- **YuE2:** use the style field for genre, rhythm, instruments, and vocal character; put sung words and structure tags in lyrics. Empty lyrics do not guarantee an instrumental in the bundled graph.
- **ACE Music Flash:** use its caption for the same sound description. Arrangement notes in section tags can guide section-specific vocals and instrumentation. The bundled ACE graph accepts caption and lyrics and plans an ABC score before rendering.

See [YuE2](../yue2-music/SKILL.md) and [ACE Music Flash](../ace-music-flash/SKILL.md) for graph-specific prompting and duration details. Use those only when the task needs model or workflow details; this skill is the focused songwriting/lyrics reference.
