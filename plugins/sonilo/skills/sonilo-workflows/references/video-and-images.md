# New videos and images

Use this for a video or picture that does not exist yet. To add sound to a
video the user already has, use the music and sound-effect tools instead.

## Before generating

1. Call `list_models` with `kind="video"` or `kind="image"`. It is free, and
   it shows what this account can run: each model's `resolutions`, `ratios`,
   `seconds`, and `max_images`. `get_account_services` does not list these
   tools. If `generate_video` or `generate_image` is not connected, or the
   list is empty, say that it is not available here and stop.
2. Use the model the user names. Otherwise take the first listed model that
   fits the requested length, resolution, and number of images, and say which
   one you used. Never use a model id that is not in the list.
3. Prices are not shown in this plugin. If the user asks for the cheapest
   model or what one costs, say so. Do not guess, search the web, or link to
   prices.
4. Validate every image URL as the skill describes. An image file on the
   user's machine (`.jpg`, `.jpeg`, `.png`, or `.webp`) can go through
   `create_upload_url`.

## Generate a video

- Call `generate_video` once, and only when the user clearly asks for a
  video. It uses more credits than most audio work: never make extra versions
  that the user did not ask for.
- `seconds` defaults to 5, `ratio` to 16:9, and `resolution` to 720p (768P on
  MiniMax models). Ask only when the request conflicts with the model's limits.
- If the user gives only a picture, write a short prompt that describes gentle
  movement in it. Do not add people, text, or events that they did not ask for.
- To start from a picture, pass `first_frame_url`; add `last_frame_url` only
  together with it. The video keeps that picture's shape. To show the same
  person, product, or style, pass `reference_image_urls`. Do not combine
  `reference_image_urls` with a first frame.
- Videos have sound by default. Set `sound=false` when the user wants a silent
  video, or asked for Sonilo music or effects to be added afterwards.

## Generate an image

- Call `generate_image` once per picture requested. `resolution` defaults to
  1K and `ratio` to 1:1.
- Pass `reference_image_urls` to change or combine pictures. Check
  `max_images` first: a model with 0 works from text only.

## Get the result

- Both tools return a `task_id`. Fetch it with `get_model_result`, never with
  `get_generation_task`, which is for music, sound effects, subtitles, and
  dubbing. If it is unclear which tool a task ID belongs to and one answers
  that the task was not found, check the other one before reporting it missing.
- An image is usually finished at once. A video usually takes one to five
  minutes: check about every 15 seconds. While it is `processing`, never start
  it again.
- On success, link each URL in `urls`. If `message` says that the link stops
  working, tell the user to download the file now.
- On failure, report the returned reason. Say that nothing was charged only
  when the message says so. Do not retry with a changed prompt unless the
  user agrees.
- A daily limit applies to these tools. If it is reached, say that they can be
  used again tomorrow (UTC). Do not suggest another route.

## Add sound to a new video

When the user asks for a new video with music or effects, generate the video
with `sound=false`, wait until it has succeeded, then pass its URL to
`video_to_video_music`, `video_to_video_sfx`, or `video_to_video_sound`. That
is a second charged step, so do it only when the user asked for the sound. If
the second step fails, deliver the silent video and say what is missing.
