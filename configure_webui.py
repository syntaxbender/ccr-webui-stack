import asyncio
import json
import os
import re
import secrets
import sys
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from urllib.request import Request, urlopen

# Reuse the application's local key for maintenance on an existing WebUI volume.
if not os.environ.get("WEBUI_SECRET_KEY") and not os.environ.get("WEBUI_JWT_SECRET_KEY"):
    key_file = Path(os.environ.get("WEBUI_SECRET_KEY_FILE", ".webui_secret_key"))
    os.environ["WEBUI_SECRET_KEY"] = key_file.read_text().strip() if key_file.is_file() else secrets.token_urlsafe(32)

from open_webui.models.access_grants import AccessGrants
from open_webui.models.config import Config
from open_webui.models.models import ModelForm, Models
from open_webui.models.users import Users
from open_webui.utils.images.connections import (
    IMAGE_CONNECTIONS_CONFIG_KEY,
    IMAGE_EDIT_DEFAULT_MODEL_CONFIG_KEY,
    IMAGE_GENERATION_DEFAULT_MODEL_CONFIG_KEY,
    normalize_image_connection,
)
from open_webui.utils.videos.connections import (
    VIDEO_CONNECTIONS_CONFIG_KEY,
    VIDEO_GENERATION_DEFAULT_MODEL_CONFIG_KEY,
)


MODEL_ID = "ccr-gpt-6.2-sol"
CODEX_PREFIX = "CodexAPI/"
LEGACY_CODEX_PREFIX = "Codex API/"
BASE_MODEL = CODEX_PREFIX + "gpt-6.2-sol"
DEFAULT_FEATURES = ["web_search", "image_generation", "code_interpreter"]
PYODIDE_IMAGE_OUTPUT = (
    "Browser Python image output: display_file accepts uploaded file IDs and terminal paths. Files under "
    "/mnt/uploads/ belong to the Pyodide file browser. To show a PNG created there in the chat, use execute_code "
    "to read it and print a single line beginning with data:image/png;base64, followed by the base64 bytes. "
    "Show the Markdown image returned by that tool. For other downloadable Pyodide outputs, direct the user to "
    "the Files tab."
)
LEGACY_IMAGE_PROMISE = " The image generation and editing tools deliver exact pixel sizes and already attach their results."
IMAGE_CONNECTION_ID = "ccr-codex-image"
IMAGE_EDIT_MIGRATED = "ccr.codex_image_edit_migrated"
IMAGE_EDIT_ENABLED = "images.edit.enable"
IMAGE_MODEL = os.environ.get("CCR_IMAGE_MODEL", "gpt-image-2")
CHAT_API_URL = os.environ.get("CCR_CHAT_API_URL", "http://ccr-gateway:8080/v1").rstrip("/")
LEGACY_TOOLS_URL = "http://ccr-media:8080/v1"
TTS_URL = os.environ.get("AUDIO_TTS_OPENAI_API_BASE_URL", "http://ccr-speech:8000/v1").rstrip("/")
TTS_MODEL = os.environ.get("AUDIO_TTS_MODEL", "speaches-ai/piper-tr_TR-dfki-medium")
TTS_VOICE = os.environ.get("AUDIO_TTS_VOICE", "0")
TTS_KEY = os.environ.get("AUDIO_TTS_OPENAI_API_KEY", "")
SEARCH_ENGINE = os.environ.get("WEB_SEARCH_ENGINE", "duckduckgo")
EFFORTS = {
    "low": "Low",
    "medium": "Medium",
    "high": "High",
    "xhigh": "Extra High",
    "max": "Max",
}
PRESETS = {
    "ccr-research": (
        "Araştırma",
        "For research requests, investigate in multiple focused steps. Use live web search for current "
        "or external facts, follow important links when possible, prefer primary sources, and check "
        "important claims against independent evidence. Distinguish directly read sources from search "
        "snippets. Cite specific sources near the claims. Report uncertainty and conflicting findings. "
        "Use the user's language and adapt the extent of research to the question.",
    ),
    "ccr-study": (
        "Çalışma Modu",
        "Tutor in the user's language. Ask about their goal or current understanding when useful. "
        "Use incremental hints, short exercises and feedback before giving away solutions, and "
        "provide a complete explanation when requested. Adjust the pace and difficulty as they learn. "
        "Use attached material, calculations or visuals when they help.",
    ),
}


async def save_model(model, existing, admin_id, message):
    if existing and model == existing.model_dump():
        return
    form = ModelForm(**model, commit_message=message)
    if existing:
        saved = await Models.update_model_by_id(form.id, form, user_id=admin_id)
    else:
        saved = await Models.insert_new_model(form, admin_id)
    if not saved:
        raise RuntimeError(f"Could not save model {form.id!r}.")


async def read_catalog(key):
    request = Request(f"{CHAT_API_URL}/models", headers={"Authorization": f"Bearer {key}"})

    def read_catalog():
        with urlopen(request, timeout=10) as response:
            return json.load(response)["data"]

    return parse_catalog(await asyncio.to_thread(read_catalog))


def parse_catalog(catalog):
    models = {
        item["id"]: item for item in catalog
        if isinstance(item, dict) and isinstance(item.get("id"), str)
        and 0 < len(item["id"]) <= 200 and item["id"].isprintable()
    }
    # Reject invalid upstream identifiers before making any workspace changes.
    if any(model_id.startswith(LEGACY_CODEX_PREFIX) for model_id in models):
        raise SystemExit("Rename the CCR provider 'Codex API' to 'CodexAPI' before syncing the catalog.")
    for model_id in models:
        if re.search(r"\s", model_id):
            raise SystemExit(f"CCR returned a model ID with whitespace: {model_id!r}. Rename it in CCR.")
    if BASE_MODEL not in models:
        raise SystemExit(f"The CCR catalog does not include {BASE_MODEL!r}.")
    return models


def catalog_preset_id(base_id):
    slug = base_id.rsplit("/", 1)[-1]
    if base_id.startswith(CODEX_PREFIX) and re.fullmatch(r"[a-z0-9][a-z0-9._-]*", slug):
        return f"ccr-{slug}"
    return f"ccr-provider-{sha256(base_id.encode()).hexdigest()[:20]}"


def catalog_model_name(item):
    display_name = item.get("display_name")
    if isinstance(display_name, str) and display_name.strip():
        return display_name.strip().removeprefix(CODEX_PREFIX).removesuffix(" (CCR)")
    slug = item["id"].rsplit("/", 1)[-1]
    match = re.fullmatch(r"gpt-([0-9]+(?:\.[0-9]+)*)(?:-([a-z][a-z0-9-]*))?", slug)
    if match:
        version, family = match.groups()
        return f"GPT-{version} {family.replace('-', ' ').title()}".strip() if family else f"GPT-{version}"
    return slug


def legacy_base_id(base_id):
    if base_id.startswith(CODEX_PREFIX):
        return LEGACY_CODEX_PREFIX + base_id.removeprefix(CODEX_PREFIX)
    return base_id


def existing_preset(previous, base_id):
    if previous.base_model_id not in (base_id, legacy_base_id(base_id)):
        raise SystemExit(f"The preset {previous.id!r} already points to another provider model.")
    preset = previous.model_dump()
    preset["base_model_id"] = base_id
    preset["name"] = preset["name"].removesuffix(" (CCR)")
    return preset


def add_effort_control(model, efforts):
    if efforts:
        model["params"].setdefault("model_controls", {}).setdefault("effort", {
            "label": "Reasoning effort",
            "options": {key: {"label": EFFORTS[key], "params": {"reasoning": {"effort": key}}} for key in efforts},
        })


def remove_legacy_model_settings(model):
    params = model["params"]
    custom = params.get("custom_params") or {}
    tools = custom.get("tools")
    if isinstance(tools, list) and {"type": "web_search"} in tools:
        remaining = [tool for tool in tools if tool != {"type": "web_search"}]
        if remaining:
            custom["tools"] = remaining
        else:
            del custom["tools"]
    prompt = params.get("system")
    if prompt and PYODIDE_IMAGE_OUTPUT + LEGACY_IMAGE_PROMISE in prompt:
        params["system"] = prompt.replace(PYODIDE_IMAGE_OUTPUT + LEGACY_IMAGE_PROMISE, PYODIDE_IMAGE_OUTPUT)


def setup_browser_model(model, item):
    model["params"].setdefault("function_calling", "native")
    supported = {
        level["effort"] for level in (item.get("supported_reasoning_levels") or [])
        if isinstance(level, dict) and isinstance(level.get("effort"), str)
    }
    add_effort_control(model, [effort for effort in EFFORTS if effort in supported])
    remove_legacy_model_settings(model)
    prompt = model["params"].get("system") or ""
    if PYODIDE_IMAGE_OUTPUT not in prompt:
        model["params"]["system"] = "\n\n".join(filter(None, (prompt, PYODIDE_IMAGE_OUTPUT)))
    metadata = model["meta"]
    if metadata.get("capabilities") is None:
        metadata["capabilities"] = {}
    for capability in ("builtin_tools", "vision", "file_upload", *DEFAULT_FEATURES):
        metadata["capabilities"].setdefault(capability, True)
    if metadata.get("builtinTools") is None:
        metadata["builtinTools"] = {}
    metadata["builtinTools"].setdefault("visualizations", True)
    metadata.setdefault("defaultFeatureIds", list(DEFAULT_FEATURES))


def remove_unsupported_ultra(model):
    effort = model.get("params", {}).get("model_controls", {}).get("effort", {})
    options = effort.get("options", {})
    if "max" not in options or options.get("ultra", {}).get("params") != {"reasoning": {"effort": "ultra"}}:
        return False
    del options["ultra"]
    if effort.get("default") == "ultra":
        effort["default"] = "max"
    return True


async def migrate_effort_choices(model_ids):
    if not model_ids:
        return
    for user in (await Users.get_users())["users"]:
        params = deepcopy(((user.settings.ui or {}) if user.settings else {}).get("params") or {})
        choices = params.get("model_controls") or {}
        changed = False
        for model_id in model_ids:
            selection = choices.get(model_id) or {}
            if selection.get("effort") == "ultra":
                selection["effort"] = "max"
                changed = True
        if changed:
            await Users.update_user_settings_by_id(user.id, {"ui": {"params": params}})


async def configure_catalog(key, admin_id):
    catalog = await read_catalog(key)
    images = await Config.get(IMAGE_CONNECTIONS_CONFIG_KEY) or []
    image_model_names = {IMAGE_MODEL.rsplit("/", 1)[-1]}
    image_model_names.update(
        model.rsplit("/", 1)[-1]
        for connection in images if (connection.get("url") or "").rstrip("/") == CHAT_API_URL
        for model in (connection.get("config") or {}).get("model_ids", [])
    )
    base_updates = []
    preset_updates = []
    default_preset = None
    for base_id, item in catalog.items():
        existing = await Models.get_model_by_id(base_id)
        # Keep the original row for history. Copy its grants and settings only on first import.
        source = existing
        if not source and base_id.startswith(CODEX_PREFIX):
            source = await Models.get_model_by_id(legacy_base_id(base_id))
        if source and source.base_model_id is not None:
            raise SystemExit(f"The catalog entry {base_id!r} conflicts with a workspace alias.")
        base = source.model_dump() if source else {
            "id": base_id, "name": base_id, "meta": {}, "params": {}, "access_grants": [],
        }
        base["id"] = base_id
        if base["name"] in (base_id, legacy_base_id(base_id)):
            base["name"] = catalog_model_name(item)
        if base_id.rsplit("/", 1)[-1] in image_model_names:
            base["meta"]["hidden"] = True
            base_updates.append((base, existing))
            continue
        setup_browser_model(base, item)
        preset_id = catalog_preset_id(base_id)
        previous = await Models.get_model_by_id(preset_id)
        if previous:
            preset = existing_preset(previous, base_id)
        else:
            preset = deepcopy({field: base[field] for field in ("name", "meta", "params", "access_grants")})
            preset.update(id=preset_id, base_model_id=base_id)
            preset["meta"].pop("hidden", None)
        setup_browser_model(preset, item)
        if base_id == BASE_MODEL:
            default_preset = preset
        base["meta"]["hidden"] = True
        base_updates.append((base, existing))
        preset_updates.append((preset, previous))

    for model_id, (name, system) in PRESETS.items():
        existing = await Models.get_model_by_id(model_id)
        if existing:
            preset = existing_preset(existing, BASE_MODEL)
        else:
            preset = deepcopy({field: default_preset[field] for field in ("meta", "params", "base_model_id", "access_grants")})
            preset.update(id=model_id, name=name)
            preset["meta"].pop("hidden", None)
            preset["params"]["system"] = system
        setup_browser_model(preset, catalog[BASE_MODEL])
        preset_updates.append((preset, existing))

    updates = base_updates + preset_updates
    await migrate_effort_choices([model["id"] for model, _ in updates if remove_unsupported_ultra(model)])
    for model, existing in updates:
        await save_model(model, existing, admin_id, "Configure CCR catalog and browser tools")
    selected = await Config.get("ui.default_models") or ""
    aliases = {preset["base_model_id"]: preset["id"] for preset, _ in preset_updates if preset["id"] not in PRESETS}
    for base_id, preset_id in aliases.copy().items():
        if base_id.startswith(CODEX_PREFIX):
            aliases[base_id.removeprefix(CODEX_PREFIX)] = preset_id
            aliases[legacy_base_id(base_id)] = preset_id
    model_ids = [model_id.strip() for model_id in selected.split(",") if model_id.strip()]
    selected_presets = ",".join(dict.fromkeys(aliases.get(model_id, model_id) for model_id in model_ids)) or MODEL_ID
    if selected_presets != selected:
        await Config.upsert({"ui.default_models": selected_presets})
    return len(preset_updates) - len(PRESETS)


def runtime_key():
    key = os.environ.get("CCR_CLIENT_KEY", "").strip()
    if not key:
        raise SystemExit("Set CCR_CLIENT_KEY in the runtime environment.")
    return key


async def sync_runtime_key():
    key = runtime_key()
    migrate_media = os.environ.get("CCR_MIGRATE_MEDIA") == "true"
    settings = await Config.get_many(
        "openai.api_base_urls", "openai.api_keys",
        IMAGE_CONNECTIONS_CONFIG_KEY, IMAGE_EDIT_DEFAULT_MODEL_CONFIG_KEY, IMAGE_EDIT_ENABLED, IMAGE_EDIT_MIGRATED,
        VIDEO_CONNECTIONS_CONFIG_KEY,
        VIDEO_GENERATION_DEFAULT_MODEL_CONFIG_KEY, "video_generation.enable",
        "web.search.engine", "web.search.external_web_search_url", "web.search.external_web_search_api_key",
        "audio.tts.engine", "audio.tts.openai.api_base_url", "audio.tts.openai.api_key",
    )
    updates = {}
    keys = list(settings.get("openai.api_keys") or [])
    for index, url in enumerate(settings.get("openai.api_base_urls") or []):
        if isinstance(url, str) and url.rstrip("/") == CHAT_API_URL:
            keys.extend([""] * max(0, index + 1 - len(keys)))
            keys[index] = key
            break
    if keys != (settings.get("openai.api_keys") or []):
        updates["openai.api_keys"] = keys

    images = settings.get(IMAGE_CONNECTIONS_CONFIG_KEY) or []
    legacy_images = False
    for connection in images:
        url = (connection.get("url") or "").rstrip("/")
        if connection.get("type", "openai") != "openai" or url not in (LEGACY_TOOLS_URL, CHAT_API_URL):
            continue
        if migrate_media and url == LEGACY_TOOLS_URL:
            legacy_images = True
            connection["url"] = CHAT_API_URL
            updates[IMAGE_CONNECTIONS_CONFIG_KEY] = images
        if migrate_media and connection["id"] == IMAGE_CONNECTION_ID and not settings.get(IMAGE_EDIT_MIGRATED):
            config = connection["config"] = connection.get("config") or {}
            config.setdefault("capabilities", {})["image_edit"] = True
            updates[IMAGE_CONNECTIONS_CONFIG_KEY] = images
            updates[IMAGE_EDIT_MIGRATED] = True
            if not settings.get(IMAGE_EDIT_ENABLED):
                updates[IMAGE_EDIT_ENABLED] = True
            model_ids = config.get("model_ids") or []
            if model_ids and not settings.get(IMAGE_EDIT_DEFAULT_MODEL_CONFIG_KEY):
                updates[IMAGE_EDIT_DEFAULT_MODEL_CONFIG_KEY] = f"{IMAGE_CONNECTION_ID}:{model_ids[0]}"
        if connection.get("key") != key:
            connection["key"] = key
            updates[IMAGE_CONNECTIONS_CONFIG_KEY] = images

    videos = settings.get(VIDEO_CONNECTIONS_CONFIG_KEY) or []
    retired_ids = set()
    for connection in videos:
        if (connection.get("url") or "").rstrip("/") != LEGACY_TOOLS_URL:
            continue
        if not migrate_media:
            if connection.get("config", {}).get("enable", True) and connection.get("key") != key:
                connection["key"] = key
                updates[VIDEO_CONNECTIONS_CONFIG_KEY] = videos
            continue
        retired_ids.add(connection["id"])
        if connection.setdefault("config", {}).get("enable", True) or connection.get("key"):
            connection["config"]["enable"] = False
            connection["key"] = ""
            updates[VIDEO_CONNECTIONS_CONFIG_KEY] = videos
    default_video = settings.get(VIDEO_GENERATION_DEFAULT_MODEL_CONFIG_KEY) or ""
    if default_video.partition(":")[0] in retired_ids:
        updates[VIDEO_GENERATION_DEFAULT_MODEL_CONFIG_KEY] = ""
    if retired_ids and settings.get("video_generation.enable") and not any(
        (connection.get("config") or {}).get("enable", True) for connection in videos
    ):
        updates["video_generation.enable"] = False

    legacy_search = (
        settings.get("web.search.engine") == "external"
        and (settings.get("web.search.external_web_search_url") or "").rstrip("/") == f"{LEGACY_TOOLS_URL}/search"
    )
    legacy_tts = (
        settings.get("audio.tts.engine") == "openai"
        and (settings.get("audio.tts.openai.api_base_url") or "").rstrip("/") == LEGACY_TOOLS_URL
    )
    if migrate_media:
        if legacy_search:
            updates.update({
                "web.search.engine": SEARCH_ENGINE,
                "web.search.external_web_search_url": "",
                "web.search.external_web_search_api_key": "",
            })
        if legacy_tts:
            updates.update(tts_settings())
    else:
        if legacy_search and settings.get("web.search.external_web_search_api_key") != key:
            updates["web.search.external_web_search_api_key"] = key
        if legacy_tts and settings.get("audio.tts.openai.api_key") != key:
            updates["audio.tts.openai.api_key"] = key
    if legacy_images or (migrate_media and legacy_search):
        admin = await Users.get_super_admin_user()
        if admin:
            for existing in await Models.get_all_models():
                model = existing.model_dump()
                base_id = model.get("base_model_id")
                if (
                    model["id"] in PRESETS
                    or model["id"].startswith(CODEX_PREFIX)
                    or (base_id and model["id"] == catalog_preset_id(base_id))
                ):
                    remove_legacy_model_settings(model)
                    await save_model(model, existing, admin.id, "Migrate CCR browser tools to native providers")

    if updates:
        await Config.upsert(updates)


def tts_settings():
    return {
        "audio.tts.engine": "openai",
        "audio.tts.openai.api_base_url": TTS_URL,
        "audio.tts.openai.api_key": TTS_KEY,
        "audio.tts.model": TTS_MODEL,
        "audio.tts.voice": TTS_VOICE,
    }


async def configure(enable_video=False, enable_web_search=False, browser_features=False):
    admin = await Users.get_super_admin_user()
    if not admin:
        raise SystemExit("Create the Open WebUI administrator before configuring the model.")
    key = runtime_key()

    if browser_features:
        await configure_catalog(key, admin.id)
    else:
        existing = await Models.get_model_by_id(MODEL_ID)
        model = existing_preset(existing, BASE_MODEL) if existing else {
            "id": MODEL_ID, "base_model_id": BASE_MODEL, "name": "GPT-6.2 Sol", "params": {}, "meta": {},
            "access_grants": [],
        }
        add_effort_control(model, EFFORTS)
        if model["meta"].get("capabilities") is None:
            model["meta"]["capabilities"] = {}
        model["meta"]["capabilities"].setdefault("image_generation", True)
        if enable_video:
            model["meta"]["capabilities"].setdefault("video_generation", True)
        await migrate_effort_choices([MODEL_ID] if remove_unsupported_ultra(model) else [])
        await save_model(model, existing, admin.id, "Configure CCR chat tools and model controls")

    connections = await Config.get(IMAGE_CONNECTIONS_CONFIG_KEY) or []
    updates = {IMAGE_CONNECTIONS_CONFIG_KEY: connections, "image_generation.enable": True}
    if not any(connection.get("id") == IMAGE_CONNECTION_ID for connection in connections):
        ccr_edit = os.environ.get("CCR_MIGRATE_MEDIA") == "true"
        connections.append(normalize_image_connection({
            "id": IMAGE_CONNECTION_ID,
            "name": "CCR / Codex Images",
            "type": "openai",
            "url": CHAT_API_URL,
            "key": key,
            "config": {
                "model_ids": [IMAGE_MODEL],
                "size": "auto",
                "capabilities": {"image_generation": True, "image_edit": ccr_edit},
                "access_grants": [],
            },
        }))
        if ccr_edit:
            updates[IMAGE_EDIT_MIGRATED] = True
            updates[IMAGE_EDIT_ENABLED] = True
            if not await Config.get(IMAGE_EDIT_DEFAULT_MODEL_CONFIG_KEY):
                updates[IMAGE_EDIT_DEFAULT_MODEL_CONFIG_KEY] = f"{IMAGE_CONNECTION_ID}:{IMAGE_MODEL}"
    if not await Config.get(IMAGE_GENERATION_DEFAULT_MODEL_CONFIG_KEY):
        updates[IMAGE_GENERATION_DEFAULT_MODEL_CONFIG_KEY] = f"{IMAGE_CONNECTION_ID}:{IMAGE_MODEL}"
    if enable_web_search and await Config.get("web.search.engine") in (None, ""):
        updates.update({"web.search.enable": True, "web.search.engine": SEARCH_ENGINE})
    if enable_video and any(
        (connection.get("config") or {}).get("enable", True)
        for connection in await Config.get(VIDEO_CONNECTIONS_CONFIG_KEY) or []
    ):
        updates["video_generation.enable"] = True
    if browser_features:
        updates.update({
            IMAGE_EDIT_ENABLED: True,
            "chat.tool_permissions.enable": True,
        })
        if not await Config.get("audio.tts.engine"):
            updates.update(tts_settings())
    if await Config.get("ui.default_models") in (None, "", BASE_MODEL):
        updates["ui.default_models"] = MODEL_ID
    await Config.upsert(updates)
    target = "the CCR catalog" if browser_features else "the GPT-6.2 Sol effort control"
    print(f"Configured {target} and the CCR image connection.")


def restrict_grants(grants):
    # Remove the previous installer's public read grant. Preserve explicit shares.
    return [grant for grant in grants if not (
        grant.get("principal_type") == "user" and grant.get("principal_id") == "*"
        and grant.get("permission") == "read"
    )]


async def restrict_existing_access():
    admin = await Users.get_super_admin_user()
    if not admin:
        raise SystemExit("Create the Open WebUI administrator first.")
    catalog = await read_catalog(runtime_key())
    ids = set(catalog) | {catalog_preset_id(model) for model in catalog} | set(PRESETS)
    for existing in await Models.get_all_models():
        if existing.id not in ids or existing.user_id != admin.id:
            continue
        if existing.base_model_id and existing.base_model_id not in catalog:
            continue
        # WebUI keeps grants separate from model updates. Revoke just the
        # legacy wildcard so concurrent changes to individual shares survive.
        await AccessGrants.revoke_access("model", existing.id, "user", "*", "read")

    settings = await Config.get_many(IMAGE_CONNECTIONS_CONFIG_KEY, "user.permissions")
    for image in settings.get(IMAGE_CONNECTIONS_CONFIG_KEY) or []:
        if image.get("id") == IMAGE_CONNECTION_ID and image.get("url", "").rstrip("/") == CHAT_API_URL:
            config = image.setdefault("config", {})
            config["access_grants"] = restrict_grants(config.get("access_grants") or [])
    permissions = settings.get("user.permissions")
    if permissions:
        permissions.setdefault("features", {}).update(video_generation=False, automations=False)
        permissions.setdefault("workspace", {}).update(models=False, knowledge=False, prompts=False)
    await Config.upsert({key: value for key, value in settings.items() if value is not None})


async def sync_catalog():
    admin = await Users.get_super_admin_user()
    if not admin:
        raise SystemExit("Create the Open WebUI administrator before registering the catalog.")
    count = await configure_catalog(runtime_key(), admin.id)
    print(f"Configured {count} CCR catalog models and {len(PRESETS)} workflow presets.")


if __name__ == "__main__":
    if "--sync-runtime-key" in sys.argv:
        asyncio.run(sync_runtime_key())
    elif "--restrict-existing-access" in sys.argv:
        asyncio.run(restrict_existing_access())
    elif "--sync-catalog" in sys.argv:
        asyncio.run(sync_catalog())
    else:
        browser_features = "--browser-features" in sys.argv
        asyncio.run(configure(
            enable_video="--video" in sys.argv,
            enable_web_search=browser_features or "--web-search" in sys.argv,
            browser_features=browser_features,
        ))
