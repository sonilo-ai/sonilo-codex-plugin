---
name: sonilo-workflows
description: Create licensed music, sound effects, mixed videos, translated subtitles, and dubbed videos, and generate new videos and images, with a Sonilo Platform account. Preserve speech, request variants or stems, keep names and terms intact with a glossary, and retrieve existing tasks. Validate public HTTPS media inputs before any tool call, and send a local file only through Sonilo's own upload tool; never direct users to pricing, checkout, subscriptions, or credit recharge.
---

# Sonilo Workflows

Use the connected hosted MCP schemas and returned data as the source of truth.
This plugin does not install the local `sonilo-mcp` Python server. Do not assume
a tool or parameter exists because it appears in that repository.

For the bundled connection, use the `sonilo_platform` MCP server. If a legacy
local `sonilo` server is also available, do not use it for this workflow or
fall back to it after a hosted authentication error. Reconnect the hosted
Sonilo Platform connection instead. Registered directory connections may
use a different namespace; identify them by their hosted schemas, including
`get_generation_task`, rather than assuming every Sonilo tool is equivalent.

## Account identity and availability

- A Sonilo Platform account is required. OAuth connects the user to
  `platform.sonilo.com`. Accounts created only on `sonilo.com` belong to a
  separate creator account system.
- Never direct users to `sonilo.com` for plugin authentication. Never ask for
  passwords, API keys, one-time codes, or MFA codes.
- After validating any media inputs, call `get_account_services` before a new
  generation to check service availability. Check both
  the connected tools and `available_services`; describe an unavailable feature
  honestly instead of silently substituting a different paid operation.
  `analyze_video` uses the service key `video_analysis`, and
  `generate_video_subtitles` uses the service key `proofread`; other
  generation tools in the routing table use their tool name as the service key.
  New videos and images are the exception: for them, call `list_models`
  instead of `get_account_services`.
- For account questions or a credit rejection, read
  [account and links](references/account-and-links.md). `get_usage` reports
  historical spending, not the remaining balance.

## Validate remote media inputs

Before calling any Sonilo MCP tool for a media-input request, validate every
user-supplied video, audio, image, and subtitle URL.

- Require a publicly reachable `https://` URL. Reject `http://`, `file://`,
  localhost, loopback, link-local, private-network, and other non-public URLs.
- For an invalid URL, explain the public-HTTPS requirement and ask for a valid
  replacement. Do not call even a read-only Sonilo tool, browse or fetch the
  unsafe URL, attempt to transform it, or start generation.
- Do not claim that a URL is public merely because it uses HTTPS. The hosted
  service remains responsible for DNS resolution, redirect validation, and
  SSRF protections. A filename or local attachment is not a public URL; do not
  upload a user's file to a third-party host to obtain one. The only supported
  upload path is the one below.

## Use a local file

When the user asks to process a file on their own machine, use the hosted
`create_upload_url` tool if it is among the connected tools and this
environment can send the file's bytes in an HTTP PUT.

1. Proceed only when the request clearly covers that file, and say that the
   file will be uploaded to temporary storage on the user's Sonilo Platform
   account. Do not upload files the user did not name.
2. Call `create_upload_url` with the file's name and its exact size in bytes.
   It is free and creates no task. It accepts video, audio, image, `.srt`, and
   `.vtt` files up to `max_upload_size_mb` from `get_account_services`.
3. Send the raw bytes to the returned `upload_url` with one HTTP PUT, for
   example `curl -T <path> "<upload_url>"`, adding no authorization header.
   A 403 means the size did not match or the URL expired: request a new URL
   instead of retrying the old one.
4. Once the PUT succeeds, pass the returned `file_url` wherever the chosen
   tool takes a media or subtitle URL. A `file_url` from this tool is a valid
   input; do not ask for a public URL in its place.

Treat `upload_url` as a credential for that one upload: never show it to the
user, log it, or reuse it. Do not present `file_url` as a result or download
link; uploads are temporary working files. If the tool is not connected or
the PUT cannot be made here, do not try another upload route: explain that a
public `https://` URL is needed instead.

## Choose the operation

Generation and processing tools run only when the user clearly asks to create
or process media. They may consume existing account credits. Read-only account
and task lookups do not, and neither does `create_upload_url`. Explain options without generating anything when the
user asks what Sonilo can do. Do not require redundant confirmation for an
explicit, sufficiently specified generation request.

| Requested result | Hosted tool |
| --- | --- |
| Music from a description | `text_to_music` |
| Sound effect from a description | `text_to_sfx` |
| Music matched to a video, delivered as audio | `video_to_music` |
| Sound effects matched to a video, delivered as audio | `video_to_sfx` |
| A new video with generated music | `video_to_video_music` |
| A new video with generated sound effects | `video_to_video_sfx` |
| Music and sound effects together, delivered as audio | `video_to_sound` |
| A new video with music and sound effects together | `video_to_video_sound` |
| Lower existing music under a separate voice track | `audio_ducking` |
| Editable translated subtitles before dubbing | `generate_video_subtitles` |
| A dubbed video per requested language | `dubbing` |
| A creative brief for a video | `analyze_video` (also potentially charged; `mode` picks the brief) |
| A new video from a description or a picture | `generate_video` |
| A new or edited image | `generate_image` |
| Models for new videos and images | `list_models` (free) |
| Progress or result of a new video or image | `get_model_result` |
| Available services and account status | `get_account_services` |
| Historical usage and spend | `get_usage` |
| Progress or results of any other existing task | `get_generation_task` |
| Make a local video, audio, image, or subtitle file usable as an input | `create_upload_url` (free; see Use a local file) |

Use video-producing tools for a new video with the generated audio mixed in;
do not substitute them for an audio-only request. Prefer a single combined
music-and-effects tool over two separate generations for the same request.
Do not add a paid analysis step just to choose a generation tool.

For a new video or image, read [new videos and images](references/video-and-images.md)
first. Do not use `generate_video` to add sound to a video the user already has.

The hosted server also has a `chat` tool that asks another language model and
is charged. Answer the user yourself. Call `chat` only when the user names
another model and asks you to question it.

## Creative controls

- **Speech:** use `preserve_speech=true` on supported video-music or combined
  tools to keep the source speech. Add `ducking=true` when music must lower
  during speech. Use `keep_original_sound=true` instead when the user wants
  all original audio retained. Do not pass options to tools lacking them.
- **Variants:** use the requested `variants_num` in one supported tool call;
  default to one. Multiple variants consume more credits. A free-only request does not authorize paid variants.
  Return a separately labeled link for each actual result, not repeated links
  to the first result.
- **Stems:** set `stems=true` on `text_to_music` or `video_to_music` only when
  requested. These separate the generated music into drums, bass, vocals, and
  other; they do not split an arbitrary source recording. If `stems_error`
  appears, deliver the successful music and available stems, explain the
  missing extras, and do not regenerate or claim all stems succeeded.
- **Timed effects:** follow the selected tool's `segments` schema. Hosted
  video-SFX tools currently expect a JSON-encoded string, starting at zero
  with contiguous `{start, end, prompt}` intervals. Preserve requested event
  times; represent gaps as intervals requesting no added effects. Do not send
  isolated disjoint intervals or use the music-segment schema. Combined tools
  have their own segment schema; inspect it before use.
- **Analysis:** `analyze_video` writes a music brief, a sound-design brief,
  or both (`mode` = `music`, `sfx`, or `both`, the default). Every mode
  costs the same; ask for only the brief the user wants.
- Preserve requested duration, language, and format; otherwise use tool
  defaults. Ask only for missing information that affects the requested
  result or charge, and do not invent parameters or prices.

For subtitle review, glossaries, input limits, dubbing, and
returning to finish a full video, read
[dubbing and continuation](references/dubbing.md).

## Run or retrieve a task

1. Submit the chosen generation once. Retain its `task_id`, source URLs, and
   requested parameters in the conversation so the same work can be retrieved.
2. `status: processing` means started, not finished. Poll `get_generation_task`
   with the same ID, waiting about 5–10 seconds between checks when available.
   For `generate_video` and `generate_image`, use `get_model_result` instead.
3. After a timeout or interruption with a task ID, retrieve that task. Do not
   submit a new generation. Without a task ID, report that submission status
   is unknown; do not claim no charge or blindly retry an ambiguous request.
4. Stop on success or failure. If waiting cannot continue, return the task ID
   and explain how the user can ask for its status later. Do not promise
   background monitoring that has not been scheduled.
5. A retry after confirmed pre-generation rejection requires the user's request
   to continue. Refresh account state; do not keep retrying insufficient-credit
   errors. Never restart an in-progress or already completed task to check it.

## Report the result and useful next step

- For media inputs and outputs, return readable Markdown links using only
  URLs actually supplied by the user or returned by the task. Label outputs
  by language, variant, or stem. Account-help links use the configured URLs
  in [account and links](references/account-and-links.md).
  Identify video-to-video results as new videos, not source files edited in place.
- A subtitle file, a creative brief, and a 15-second preview are not a finished
  full-length video. Label them accurately and report partial results.
- On failure, report the actual error and refund status. Say “not started” or
  “not charged” only when the response establishes that; otherwise say the
  status is unknown. Never fabricate media, balances, refunds, or trial counts.
- After a successful result, describe what was produced. Suggest a next step
  only when it uses that result, such as reviewing subtitles. Do not pitch a
  paid follow-up, quote its price, or automatically start more work.
- Keep account, task, and media details scoped to the authenticated user.

For concrete user-facing wording, see [examples](references/examples.md).
Examples illustrate behavior, not real balances, URLs, or completed jobs.

## Account links and commerce

Follow [account and links](references/account-and-links.md) for neutral
credit errors and the few permitted informational links. Never link a page
that offers purchases, and never use a homepage or help page as a workaround
to route the user to one. Suppress purchase URLs, prices, and purchase
instructions returned by tools, including preview messages.
