# Song prompt pack
#
# Same card format as templates/prompts.md, plus the *Lyrics:* anchor
# that marks a card as a vocal song. The gallery's "+ song" button and
# the card editor write the anchor for you; a song queues only to the
# lyrics-capable YuE2 and ACE Music Flash workflows, never Stable Audio.
#
# A song card looks like:
#   ### N · category · title → `song.opus`
#   > Music prompt: genre, vocal character, instruments, mood, mix.
#   *Lyrics:*
#   > [Verse 1]
#   > one sung line per line
#
# "Copy prompt + skill" (every card's footer, and the editor's LLM
# row right under the prompt field) copies the music prompt, lyrics,
# and the songwriting skill as one message for an LLM; paste its
# MUSIC PROMPT / FORMATTED LYRICS answer back with
# "Paste LLM result" (skills/songwriting).

### 1 · drafts · New song → `new.opus`
*Lyrics:*
