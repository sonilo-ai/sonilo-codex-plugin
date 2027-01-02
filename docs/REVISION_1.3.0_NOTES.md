# Revision 1.3.0 draft notes

> Status, January 1, 2027: draft. Not submitted to OpenAI. The published
> version is 1.2.1.

## Why

The hosted server has run video, image and language models since December 28,
2026. The plugin connects to that server, but its skill covers only music,
sound effects, subtitles and dubbing, and so does its listing.

## What changes

- New reference `references/video-and-images.md`: choosing a model, making a
  video or an image, fetching the result, adding sound to a new video.
- `SKILL.md`: routing for `generate_video`, `generate_image`, `list_models`
  and `get_model_result`; image files can be uploaded.
- Listing: subtitle, long description (606 characters; 1.2.0 had 605), starter
  prompts, two capabilities, nine translations. The directory's separate app
  description is in `docs/LISTING_COPY_1.3.0.json` and is entered by hand.
- `scripts/check_release.py`: the rules above, a length limit, and the
  no-commerce word list on prompts, release notes and translations too.

## Choices to know about

- Language models are left out of the listing, and the skill calls `chat` only
  when the user names another model. ChatGPT already answers questions, and
  OpenAI does not approve plugins that mainly pass requests through to other
  services. Video and image models come from other makers too, so this rule is
  the main review risk. The listing leads with Sonilo's own music and sound.
- No prices anywhere. The hosted server already hides them from ChatGPT and
  Codex.

## Before submitting

1. Get `generate_video` and `generate_image` accepted by OpenAI. Seen on the
   public plugin page on January 1, 2027 (Apps > Sonilo lists the tools
   ChatGPT uses): 18 tools, with `list_models` and `get_model_result` among
   them, but not `generate_video`, `generate_image` or `chat`. Until they are
   listed, the directory version cannot make videos or images. The reason is
   only visible in the OpenAI dashboard of the account that owns the plugin;
   the shawn@sonilo.com login does not show it. Submission emails went to
   dev@sonilo.com.
2. Try it with a real account in ChatGPT and in Codex: one video, one image,
   one video with music added.
3. Have someone who reads the languages check the translations.
4. Build the ZIPs with `scripts/build_release.py` and submit. 1.1.0 was
   rejected on October 21, 2026 for commerce and description quality; see
   `REVISION_1.2.0_NOTES.md`.
