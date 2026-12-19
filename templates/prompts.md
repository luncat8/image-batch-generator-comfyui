# Prompt pack
#
# One card per "### N · category · title → `target`" heading. The quoted
# lines under it are the prompt text; a blank quoted line (">") starts a
# second variant of the same card. Targets are relative filenames with
# an extension and decide where a render is saved.
#
# Optional lines inside a card:
#   *Style: …*                  short style note kept with the card
#   *Aspect: 16:9 · 1.5 MP.*    aspect ratio and megapixels for images
#   *For: workflow_stem*        model-specific block; its quoted text
#                               below it is used for that workflow only
#   *Lyrics:*                   sung words; marks the card as a vocal
#                               song - see templates/song.md. Songs
#                               queue only to the lyrics-capable YuE2
#                               and ACE workflows, never Stable Audio.
#
# The card below is a draft: it has no text, so it never queues. Type
# its text, or use "+ prompt" / "+ from template" to add another card.

### 1 · drafts · New prompt → `new.png`
