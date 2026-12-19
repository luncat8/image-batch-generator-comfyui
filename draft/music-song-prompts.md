implement song prompts for audio models that support song.

new anchor in workflow

text field for lyrics below main prompt

new skills for songs - it is different from instrumental, so maybe better to keep it separate to not overflow context of agent who use it with other mode.

in GUI field for lyrics.

in GUI near field - button to copy prompt to format lyrics to compatible format.

use case:

user click to add new prompt. if he want lyrics - he paste text in field, then he can press button to get prompt that ask to format this lyrics and improve music prompt - then he (after llm done with it) paste formatted lyrics and if need also improved music prompt back to GUI fields and can press queue to generate in comfyui

should not say about 'need add md file first' or 'no template', user just want to add new prompt to project - so if no file - create it. this part of architecture should be reworked.  and add templates files.