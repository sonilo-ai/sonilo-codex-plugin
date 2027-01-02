#!/usr/bin/env python3
"""Validate the Sonilo Codex plugin package and optional production surfaces."""

from __future__ import annotations

import argparse
import json
import re
import struct
import sys
import urllib.error
import urllib.request
import zlib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PLUGIN_ROOT = ROOT / "plugins" / "sonilo"
MANIFEST_PATH = PLUGIN_ROOT / ".codex-plugin" / "plugin.json"
MCP_PATH = PLUGIN_ROOT / ".mcp.json"
WORKFLOW_SKILL_PATH = PLUGIN_ROOT / "skills" / "sonilo-workflows" / "SKILL.md"
WORKFLOW_AGENT_PATH = PLUGIN_ROOT / "skills" / "sonilo-workflows" / "agents" / "openai.yaml"
MARKETPLACE_PATH = ROOT / ".agents" / "plugins" / "marketplace.json"
MCP_URL = "https://api.sonilo.com/mcp"
RESOURCE_METADATA_URL = f"{MCP_URL}/.well-known/oauth-protected-resource"
RFC_RESOURCE_METADATA_URL = "https://api.sonilo.com/.well-known/oauth-protected-resource/mcp"
AUTHORIZATION_SERVER = "https://clerk.platform.sonilo.com/"
# OpenAI rejected 1.1.0 (October 21, 2026) for facilitating commerce in digital
# goods. These pages carry View pricing / View billing / Add funds buttons, so
# no shipped guidance may link them, and the listing copy stays free of money talk.
PURCHASE_PATHS = ("usage-and-entitlements", "platform.sonilo.com/pricing", "dashboard/billing")
LISTING_COMMERCE_TERMS = ("balance", "fund", "free trial", "usd", "pricing", "credit", "billing", "purchase")
PAID_TOOL_NAMES = {
    "text_to_music",
    "text_to_sfx",
    "video_to_music",
    "video_to_sfx",
    "video_to_video_music",
    "video_to_video_sfx",
    "audio_ducking",
    "video_to_sound",
    "video_to_video_sound",
    "generate_video_subtitles",
    "dubbing",
    "analyze_video",
    "generate_video",
    "generate_image",
}


class CheckFailure(RuntimeError):
    """Raised when a release invariant is not satisfied."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise CheckFailure(message)


def load_json(path: Path) -> dict:
    require(path.is_file(), f"missing file: {path.relative_to(ROOT)}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CheckFailure(f"invalid JSON in {path.relative_to(ROOT)}: {exc}") from exc


def paeth_predictor(left: int, above: int, upper_left: int) -> int:
    estimate = left + above - upper_left
    left_distance = abs(estimate - left)
    above_distance = abs(estimate - above)
    upper_left_distance = abs(estimate - upper_left)
    if left_distance <= above_distance and left_distance <= upper_left_distance:
        return left
    if above_distance <= upper_left_distance:
        return above
    return upper_left


def check_opaque_white_png(path: Path, *, require_square: bool = False) -> None:
    """Verify an RGB8 PNG has no transparency and a pure-white outer background."""
    data = path.read_bytes()
    require(data.startswith(b"\x89PNG\r\n\x1a\n"), f"{path.relative_to(ROOT)} is not a PNG")

    offset = 8
    header: tuple[int, int, int, int, int] | None = None
    compressed = bytearray()
    has_transparency_chunk = False
    while offset + 12 <= len(data):
        length = struct.unpack(">I", data[offset : offset + 4])[0]
        chunk_type = data[offset + 4 : offset + 8]
        chunk_data = data[offset + 8 : offset + 8 + length]
        require(len(chunk_data) == length, f"truncated PNG chunk in {path.relative_to(ROOT)}")
        offset += 12 + length
        if chunk_type == b"IHDR":
            width, height, bit_depth, color_type, compression, filtering, interlace = struct.unpack(
                ">IIBBBBB", chunk_data
            )
            require(compression == 0 and filtering == 0, f"unsupported PNG encoding in {path.relative_to(ROOT)}")
            require(interlace == 0, f"interlaced PNG is not allowed: {path.relative_to(ROOT)}")
            header = (width, height, bit_depth, color_type, interlace)
        elif chunk_type == b"IDAT":
            compressed.extend(chunk_data)
        elif chunk_type == b"tRNS":
            has_transparency_chunk = True
        elif chunk_type == b"IEND":
            break

    require(header is not None, f"missing PNG header: {path.relative_to(ROOT)}")
    width, height, bit_depth, color_type, _ = header
    require(width > 0 and height > 0, f"invalid PNG dimensions: {path.relative_to(ROOT)}")
    if require_square:
        require(width == height, f"plugin icon must be square: {path.relative_to(ROOT)}")
    require(bit_depth == 8 and color_type == 2, f"PNG must be opaque RGB8: {path.relative_to(ROOT)}")
    require(not has_transparency_chunk, f"PNG must not contain transparency: {path.relative_to(ROOT)}")

    bytes_per_pixel = 3
    stride = width * bytes_per_pixel
    scanlines = zlib.decompress(bytes(compressed))
    require(
        len(scanlines) == (stride + 1) * height,
        f"unexpected PNG pixel data size: {path.relative_to(ROOT)}",
    )

    previous = bytearray(stride)
    corner_pixels: list[bytes] = []
    position = 0
    for row_index in range(height):
        filter_type = scanlines[position]
        position += 1
        encoded = scanlines[position : position + stride]
        position += stride
        decoded = bytearray(stride)
        for index, value in enumerate(encoded):
            left = decoded[index - bytes_per_pixel] if index >= bytes_per_pixel else 0
            above = previous[index]
            upper_left = previous[index - bytes_per_pixel] if index >= bytes_per_pixel else 0
            if filter_type == 0:
                prediction = 0
            elif filter_type == 1:
                prediction = left
            elif filter_type == 2:
                prediction = above
            elif filter_type == 3:
                prediction = (left + above) // 2
            elif filter_type == 4:
                prediction = paeth_predictor(left, above, upper_left)
            else:
                raise CheckFailure(f"unsupported PNG filter in {path.relative_to(ROOT)}")
            decoded[index] = (value + prediction) & 0xFF
        if row_index in (0, height - 1):
            corner_pixels.extend((bytes(decoded[:3]), bytes(decoded[-3:])))
        previous = decoded

    require(
        corner_pixels == [b"\xff\xff\xff"] * 4,
        f"PNG corners must be pure white: {path.relative_to(ROOT)}",
    )


def check_local() -> None:
    manifest = load_json(MANIFEST_PATH)
    mcp_config = load_json(MCP_PATH)
    marketplace = load_json(MARKETPLACE_PATH)

    require(manifest.get("name") == "sonilo", "manifest name must be sonilo")
    require(
        re.fullmatch(r"\d+\.\d+\.\d+", manifest.get("version", "")) is not None,
        "manifest version must be a plain semver string",
    )
    require(manifest.get("skills") == "./skills/", "manifest must reference bundled skills")
    require(manifest.get("mcpServers") == "./.mcp.json", "manifest must reference .mcp.json")
    require(WORKFLOW_SKILL_PATH.is_file(), "bundled sonilo-workflows skill is missing")
    require(WORKFLOW_AGENT_PATH.is_file(), "bundled sonilo-workflows agent metadata is missing")
    servers = mcp_config.get("mcpServers", {})
    require(set(servers) == {"sonilo_platform"}, "hosted MCP must avoid the legacy local sonilo server name")
    sonilo_mcp = servers["sonilo_platform"]
    require(sonilo_mcp.get("type") == "http", "MCP transport type must be http")
    require(sonilo_mcp.get("url") == MCP_URL, f"MCP URL must be {MCP_URL}")
    # Local Codex installs read this file as is. The OpenAI Platform package
    # drops "scopes" (scripts/build_release.py): the portal app already has
    # its OAuth connection and rejects any auth setting in the ZIP.
    require(sonilo_mcp.get("scopes") == ["profile"], "MCP OAuth scope must be limited to profile")
    require(
        set(sonilo_mcp) == {"type", "url", "scopes"},
        "MCP config must contain only the endpoint and least-privilege OAuth scope",
    )

    author = manifest.get("author", {})
    require(author.get("name") == "Sonilo", "public author name must be Sonilo")
    require(author.get("email") == "support@sonilo.com", "support email is missing")
    require(author.get("url") == "https://platform.sonilo.com", "author URL must use Sonilo Platform")
    require(manifest.get("homepage") == "https://platform.sonilo.com", "homepage must use Sonilo Platform")

    interface = manifest.get("interface", {})
    require(interface.get("shortDescription") == "Music, sound, video & images", "portal subtitle is out of sync")
    require(len(interface["shortDescription"]) <= 30, "portal subtitle exceeds 30 characters")
    default_prompts = interface.get("defaultPrompt")
    require(
        isinstance(default_prompts, list) and len(default_prompts) == 3,
        "manifest must contain exactly three starter prompts",
    )
    require(
        all(isinstance(prompt, str) and prompt.strip() for prompt in default_prompts),
        "manifest starter prompts must be non-empty strings",
    )
    require(interface.get("category") == "Creativity", "plugin category must be Creativity")
    require(interface.get("developerName") == "Sonilo", "public developer name must be Sonilo")
    require(
        "Sonilo Platform account" in interface.get("longDescription", ""),
        "long description must name the required Sonilo Platform account",
    )
    require(
        "Sonilo.com creator accounts are separate" in interface.get("longDescription", ""),
        "long description must disclose the separate creator account system",
    )
    require(
        "newly mixed videos" in interface.get("longDescription", ""),
        "long description must describe the video-to-video workflows",
    )
    long_description = interface.get("longDescription", "").lower()
    for term in LISTING_COMMERCE_TERMS:
        require(term not in long_description, f"long description must not mention {term!r}")
    capabilities = set(interface.get("capabilities", []))
    for capability in capabilities:
        require(
            not any(term in capability.lower() for term in LISTING_COMMERCE_TERMS),
            f"capability {capability!r} reads as commerce",
        )
    require("Video soundtrack generation" in capabilities, "video soundtrack capability is missing")
    require("Video sound-effect generation" in capabilities, "video sound-effect capability is missing")
    require("Video generation" in capabilities, "video generation capability is missing")
    require("Image generation" in capabilities, "image generation capability is missing")
    # 1.1.0 was also rejected for its description. Ours was 818 characters then,
    # 605 when 1.2.0 was approved.
    require(len(interface["longDescription"]) <= 650, "long description exceeds 650 characters")
    publication = manifest.get("extensions", {}).get("com.openai", {}).get("publication", {})
    texts = [*default_prompts, interface["shortDescription"], publication.get("release_notes", "")]
    bullets = interface["longDescription"].count("•")
    for locale, translation in publication.get("translations", {}).items():
        texts.append(translation["description"])
        require(
            translation["description"].count("•") == bullets,
            f"{locale} description does not match the English one",
        )
    for text in texts:
        for term in LISTING_COMMERCE_TERMS:
            require(term not in text.lower(), f"listing text must not mention {term!r}: {text[:60]!r}")
    expected_urls = {
        "websiteURL": "https://platform.sonilo.com",
        # All four listing URLs are required for a public MCP listing; homepage
        # and author.url do not fill them (developers.openai.com/plugins/deploy/submission).
        "supportURL": "https://platform.sonilo.com",
        "privacyPolicyURL": "https://sonilo.com/privacy-policy",
        "termsOfServiceURL": "https://sonilo.com/terms-of-service",
    }
    for field, expected in expected_urls.items():
        require(interface.get(field) == expected, f"{field} must be {expected}")

    for field in ("composerIcon", "logo"):
        relative_path = interface.get(field)
        require(
            isinstance(relative_path, str) and relative_path.startswith("./"),
            f"{field} must use a ./ path",
        )
        asset_path = PLUGIN_ROOT / relative_path[2:]
        require(asset_path.is_file(), f"missing {field}: {relative_path}")
        check_opaque_white_png(asset_path, require_square=field == "composerIcon")

    skill = WORKFLOW_SKILL_PATH.read_text(encoding="utf-8")
    require(skill.startswith("---\nname: sonilo-workflows\n"), "skill frontmatter is invalid")
    # References ship with the skill and are loaded only for the relevant workflow.
    # Validate actual links so a missing packaged reference cannot silently drop
    # account or dubbing guidance from the installed plugin.
    references = re.findall(r"\]\((references/[^)]+\.md)\)", skill)
    require(bool(references), "skill must link its workflow references")
    for relative_path in set(references):
        reference = WORKFLOW_SKILL_PATH.parent / relative_path
        require(reference.is_file(), f"missing bundled reference: {relative_path}")
    guidance = skill + "\n" + "\n".join(
        (WORKFLOW_SKILL_PATH.parent / path).read_text(encoding="utf-8")
        for path in sorted(set(references))
    )
    require(
        "Validate public HTTPS media inputs before any tool call" in skill,
        "skill metadata must advertise media-input validation",
    )
    require(
        "never direct users to pricing, checkout, subscriptions, or credit recharge" in skill,
        "skill metadata must advertise the no-commerce boundary",
    )
    require("only when the user clearly asks" in skill, "skill must guard paid operations")
    for tool_name in PAID_TOOL_NAMES:
        require(f"`{tool_name}`" in skill, f"skill is missing paid tool guidance for {tool_name}")
    require(
        "new video with the generated audio mixed in" in skill,
        "skill must distinguish video-producing tools from audio-only tools",
    )
    require("`preserve_speech=true`" in skill, "skill must document speech preservation routing")
    require("isolate_vocals" not in guidance, "obsolete local-only parameter in hosted guidance")
    require("A Sonilo Platform account is required" in skill, "skill must state the required account system")
    require(
        "Accounts created only on `sonilo.com`" in skill,
        "skill must disclose that sonilo.com accounts are separate",
    )
    require(
        "Never direct users to `sonilo.com` for plugin authentication" in skill,
        "skill must not route authentication to the wrong account system",
    )
    require(
        "Before calling any Sonilo MCP tool for a media-input request" in skill,
        "skill must validate remote media before any MCP call",
    )
    require(
        "Do not call even a read-only Sonilo tool" in skill,
        "skill must reject unsafe media URLs without account lookups",
    )
    # `proofread` survives only as the service key that get_account_services
    # reports; the hosted server no longer lists a tool by that name.
    require(
        "| `proofread` |" not in guidance and "use `proofread`" not in guidance
        and "Run `proofread`" not in guidance,
        "guidance must not route to the retired proofread tool name",
    )
    require(
        "uses the service key `proofread`" in skill,
        "skill must map generate_video_subtitles to its proofread service key",
    )
    require("`create_upload_url`" in skill, "skill is missing local-file upload guidance")
    require(
        "upload a user's file to a third-party host" in skill,
        "skill must confine local-file uploads to Sonilo's upload URL",
    )
    require(
        "never show it to the\nuser" in skill,
        "skill must keep the one-time upload URL out of replies",
    )
    require(
        "do not try another upload route" in skill,
        "skill must fall back to a public link when an upload cannot run",
    )
    require(
        "Do not provide or direct users to pricing, checkout, subscription, credit" in guidance,
        "skill must not direct users to purchase or recharge",
    )
    require(
        "do not repeat or paraphrase the URL" in guidance,
        "skill must suppress purchase URLs returned by tools",
    )
    require(
        "to visit a website,\n  account, billing, or pricing page" in guidance,
        "skill must not indirectly route users to purchase destinations",
    )
    # Hosted MCP features the skill must explain (see sonilo-api-dashboard
    # app/mcp_server.py), and parameters that exist only on the REST API or
    # behind a production-off flag, which the skill must not suggest.
    require(
        "`dubbing.glossary` works only together with `dubbing.subtitles`" in guidance,
        "guidance must say a dubbing glossary needs approved scripts",
    )
    require("`generate_video_subtitles.glossary`" in guidance, "guidance must cover the subtitle glossary")
    require("`source_language`" in guidance, "guidance must cover the subtitle source_language hint")
    require("(`mode` = `music`, `sfx`, or `both`" in skill, "skill must cover analyze_video modes")
    for limit in ("up to 300 seconds", "at most 400 MB", "at least 360 px"):
        require(limit in guidance, f"guidance must state the input limit: {limit}")
    for name in ("audio_ref_url", "cover_ref_url", "detect_speakers", "detect_emotions", "export_stems"):
        require(name not in guidance, f"guidance must not suggest {name}, which the hosted MCP does not offer")
    # New videos and images come back from their own result tool, and prices are
    # not shown to ChatGPT or Codex (app/services/mcp_models.py).
    for tool_name in ("list_models", "get_model_result"):
        require(f"`{tool_name}`" in skill, f"skill is missing {tool_name}")
    require(
        "Fetch it with `get_model_result`, never with\n  `get_generation_task`" in guidance,
        "guidance must keep the two result tools apart",
    )
    require(
        "Do not guess, search the web, or link to\n   prices" in guidance,
        "guidance must not send users looking for model prices",
    )
    require("never start\n  it again" in guidance, "guidance must not restart a video that is being made")
    require("another model and asks you to question it" in skill, "skill must keep the charged chat tool opt-in")
    for path in PURCHASE_PATHS:
        require(path not in guidance, f"guidance must not link a purchase page ({path})")
    require(
        "Do not add links, prices, purchase steps, or suggestions to add funds" in guidance,
        "credit errors must stay free of links and purchase prompts",
    )
    skill_description = skill.split("\n---\n", 1)[0]
    require("balance" not in skill_description.lower(), "skill metadata must not advertise balances")
    require("Poll `get_generation_task`" in skill, "skill must document asynchronous polling")
    agent_metadata = WORKFLOW_AGENT_PATH.read_text(encoding="utf-8")
    require('value: "sonilo_platform"' in agent_metadata, "skill dependency must match the hosted MCP server name")
    require(f'url: "{MCP_URL}"' in agent_metadata, "skill agent metadata has the wrong MCP URL")

    entries = marketplace.get("plugins", [])
    entry = next((item for item in entries if item.get("name") == "sonilo"), None)
    require(entry is not None, "marketplace is missing the sonilo entry")
    require(entry.get("source", {}).get("path") == "./plugins/sonilo", "marketplace source path is wrong")
    require(entry.get("policy", {}).get("installation") == "AVAILABLE", "installation policy must be AVAILABLE")
    require(entry.get("policy", {}).get("authentication") == "ON_INSTALL", "authentication policy must be ON_INSTALL")
    require(entry.get("category") == "Creativity", "marketplace category must be Creativity")


def request(url: str, *, method: str = "GET") -> tuple[int, dict[str, str], bytes]:
    req = urllib.request.Request(
        url,
        method=method,
        headers={"Accept": "application/json", "User-Agent": "sonilo-plugin-release-check/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            headers = {name.lower(): value for name, value in response.headers.items()}
            return response.status, headers, response.read()
    except urllib.error.HTTPError as exc:
        headers = {name.lower(): value for name, value in exc.headers.items()}
        return exc.code, headers, exc.read()
    except urllib.error.URLError as exc:
        raise CheckFailure(f"could not reach {url}: {exc.reason}") from exc


def check_live() -> None:
    status, headers, _ = request(MCP_URL)
    require(status == 401, f"unauthenticated MCP request returned {status}, expected 401")
    challenge = headers.get("www-authenticate", "")
    require("Bearer" in challenge, "MCP response is missing the Bearer challenge")
    require(RESOURCE_METADATA_URL in challenge, "MCP challenge points at the wrong resource metadata URL")

    def validate_resource_metadata(metadata_url: str, body: bytes) -> None:
        try:
            metadata = json.loads(body)
        except json.JSONDecodeError as exc:
            raise CheckFailure(f"resource metadata at {metadata_url} is not valid JSON") from exc
        require(metadata.get("resource") == MCP_URL, "resource metadata contains the wrong resource")
        require(AUTHORIZATION_SERVER in metadata.get("authorization_servers", []), "authorization server is missing")
        require("profile" in metadata.get("scopes_supported", []), "profile scope is missing")
        require("header" in metadata.get("bearer_methods_supported", []), "header bearer method is missing")

    status, _, body = request(RESOURCE_METADATA_URL)
    require(status == 200, f"resource metadata at {RESOURCE_METADATA_URL} returned {status}, expected 200")
    validate_resource_metadata(RESOURCE_METADATA_URL, body)

    status, _, body = request(RFC_RESOURCE_METADATA_URL)
    require(
        status == 200,
        f"RFC discovery fallback at {RFC_RESOURCE_METADATA_URL} returned {status}, expected 200",
    )
    validate_resource_metadata(RFC_RESOURCE_METADATA_URL, body)

    manifest = load_json(MANIFEST_PATH)
    interface = manifest["interface"]
    for field in ("websiteURL", "privacyPolicyURL", "termsOfServiceURL"):
        status, _, _ = request(interface[field])
        require(status == 200, f"{field} returned {status}, expected 200")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="also check production HTTP and OAuth metadata")
    args = parser.parse_args()

    try:
        check_local()
        if args.live:
            check_live()
    except CheckFailure as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1

    scope = "local and live" if args.live else "local"
    print(f"PASS: Sonilo release checks ({scope})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
