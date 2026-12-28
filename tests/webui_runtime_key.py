import os
import unittest
from copy import deepcopy
from unittest.mock import AsyncMock, patch

import configure_webui as webui
from open_webui.models.models import ModelModel
from pydantic import ValidationError


class CatalogSync(unittest.IsolatedAsyncioTestCase):
    def test_invalid_ids_are_rejected_before_sync(self):
        with self.assertRaisesRegex(SystemExit, "Rename the CCR provider"):
            webui.parse_catalog([{"id": "Codex API/gpt-6.2-sol"}])
        with self.assertRaisesRegex(SystemExit, "whitespace"):
            webui.parse_catalog([{"id": webui.BASE_MODEL}, {"id": "Other Provider/model"}])

    async def test_invalid_id_cannot_be_saved(self):
        with patch.object(webui.Models, "insert_new_model", AsyncMock()) as insert:
            with self.assertRaises(ValidationError):
                await webui.save_model(
                    {"id": "Codex API/gpt-test", "name": "Friendly name", "meta": {}, "params": {}},
                    None, "admin", "test",
                )
            insert.assert_not_awaited()

    async def test_rename_preserves_aliases_grants_and_custom_settings(self):
        old = "Codex API/gpt-6.2-sol"
        new = "CodexAPI/gpt-6.2-sol"
        rows = {}
        def model(**kwargs):
            return ModelModel(user_id="admin", created_at=0, updated_at=0, is_active=True,
                              meta={}, params={"system": "Keep this"}, access_grants=[], **kwargs)
        rows[old] = model(id=old, name="GPT-6.2 Sol")
        for alias in (webui.MODEL_ID, *webui.PRESETS):
            rows[alias] = model(id=alias, name="My preset", base_model_id=old)
        catalog = webui.parse_catalog([{"id": new}, {"id": "CodexAPI/gpt-6-luna"}])
        async def lookup(model_id):
            return rows.get(model_id)
        with (
            patch.object(webui, "read_catalog", AsyncMock(return_value=catalog)),
            patch.object(webui.Config, "get", AsyncMock(side_effect=[[], old])),
            patch.object(webui.Config, "upsert", AsyncMock()) as upsert,
            patch.object(webui.Models, "get_model_by_id", lookup),
            patch.object(webui.Models, "insert_new_model", AsyncMock()) as insert,
            patch.object(webui.Models, "update_model_by_id", AsyncMock()) as update,
        ):
            await webui.configure_catalog("fixture", "admin")
        created = {call.args[0].id: call.args[0] for call in insert.await_args_list}
        changed = {call.args[0]: call.args[1] for call in update.await_args_list}
        self.assertEqual(created[new].access_grants, [])
        self.assertTrue(created[new].meta.hidden)
        self.assertEqual(created["ccr-gpt-6-luna"].access_grants, [])
        self.assertEqual(created["ccr-gpt-6-luna"].name, "GPT-6 Luna")
        self.assertEqual(set(changed), {webui.MODEL_ID, *webui.PRESETS})
        for form in changed.values():
            self.assertEqual(form.base_model_id, new)
            self.assertEqual(form.name, "My preset")
            self.assertTrue(form.params.system.startswith("Keep this"))
            self.assertEqual(form.access_grants, [])
        upsert.assert_awaited_once_with({"ui.default_models": "ccr-gpt-6.2-sol"})

    def test_restrict_existing_grants_keeps_explicit_shares(self):
        share = {"principal_type": "group", "principal_id": "team", "permission": "read"}
        public = {"principal_type": "user", "principal_id": "*", "permission": "read"}
        self.assertEqual(webui.restrict_grants([share, public]), [share])

    async def test_browser_setup_does_not_grant_features_to_all_users(self):
        with (
            patch.dict(os.environ, {"CCR_CLIENT_KEY": "fixture"}),
            patch.object(webui.Users, "get_super_admin_user", AsyncMock(return_value=AsyncMock(id="admin"))),
            patch.object(webui, "configure_catalog", AsyncMock()),
            patch.object(webui.Config, "get", AsyncMock(return_value=None)),
            patch.object(webui.Config, "upsert", AsyncMock()) as upsert,
        ):
            await webui.configure(browser_features=True)
        changes = upsert.await_args.args[0]
        self.assertNotIn("user.permissions", changes)
        self.assertNotIn("automations.enable", changes)
        self.assertNotIn("subagents.enable", changes)
        self.assertEqual(changes[webui.IMAGE_CONNECTIONS_CONFIG_KEY][0]["config"]["access_grants"], [])

    def test_unrelated_provider_cannot_be_rebound(self):
        with self.assertRaisesRegex(SystemExit, "another provider"):
            webui.existing_preset(
                ModelModel(id=webui.MODEL_ID, name="Another", base_model_id="Other/gpt-6.2-sol",
                           user_id="admin", created_at=0, updated_at=0, is_active=True, meta={}, params={}),
                webui.BASE_MODEL,
            )


class RuntimeKeySync(unittest.IsolatedAsyncioTestCase):
    async def test_rotation_updates_only_managed_destinations(self):
        settings = {
            "openai.api_base_urls": ["https://other.example/v1", f"{webui.CHAT_API_URL}/", webui.CHAT_API_URL],
            "openai.api_keys": ["other-provider-fixture", "old-ccr-fixture", "separate-ccr-fixture"],
            webui.IMAGE_CONNECTIONS_CONFIG_KEY: [
                {"id": webui.IMAGE_CONNECTION_ID, "url": webui.CHAT_API_URL, "key": "old-ccr-fixture"},
                {"id": "other-images", "url": "https://other.example/v1", "key": "other-provider-fixture"},
                {"id": "ccr-fast-image", "url": webui.CHAT_API_URL, "key": "old-ccr-fixture"},
            ],
            webui.VIDEO_CONNECTIONS_CONFIG_KEY: [
                {"id": "other-video", "url": "https://other.example/v1", "key": "other-provider-fixture"},
            ],
            "web.search.engine": "duckduckgo",
            "audio.tts.engine": "openai",
            "audio.tts.openai.api_base_url": webui.TTS_URL,
            "audio.tts.openai.api_key": "not-needed",
        }
        expected = deepcopy(settings)
        expected["openai.api_keys"][1] = "new-ccr-fixture"
        expected[webui.IMAGE_CONNECTIONS_CONFIG_KEY][0]["key"] = "new-ccr-fixture"
        expected[webui.IMAGE_CONNECTIONS_CONFIG_KEY][2]["key"] = "new-ccr-fixture"
        changed = {name: value for name, value in expected.items() if value != settings[name]}

        with (
            patch.dict(os.environ, {"CCR_CLIENT_KEY": "new-ccr-fixture"}),
            patch.object(webui.Config, "get_many", AsyncMock(return_value=deepcopy(settings))),
            patch.object(webui.Config, "upsert", AsyncMock()) as upsert,
        ):
            await webui.sync_runtime_key()
            upsert.assert_awaited_once_with(changed)

    async def test_managed_id_on_external_url_is_left_alone(self):
        settings = {webui.IMAGE_CONNECTIONS_CONFIG_KEY: [
            {"id": webui.IMAGE_CONNECTION_ID, "url": "https://other.example/v1", "key": "other-provider-fixture"},
        ]}
        with (
            patch.dict(os.environ, {"CCR_CLIENT_KEY": "new-ccr-fixture"}),
            patch.object(webui.Config, "get_many", AsyncMock(return_value=settings)),
            patch.object(webui.Config, "upsert", AsyncMock()) as upsert,
        ):
            await webui.sync_runtime_key()
            upsert.assert_not_awaited()

    async def test_migrate_legacy_media_and_keep_other_video_provider(self):
        images_key = webui.IMAGE_CONNECTIONS_CONFIG_KEY
        image_edit_default_key = webui.IMAGE_EDIT_DEFAULT_MODEL_CONFIG_KEY
        videos_key = webui.VIDEO_CONNECTIONS_CONFIG_KEY
        video_default_key = webui.VIDEO_GENERATION_DEFAULT_MODEL_CONFIG_KEY
        settings = {
            images_key: [{
                "id": webui.IMAGE_CONNECTION_ID, "url": webui.LEGACY_TOOLS_URL, "key": "old-ccr",
                "config": {"size": "auto", "access_grants": [], "capabilities": {"image_edit": True}},
            }, {
                "id": "other-editor", "url": "https://other.example/v1", "key": "other-provider",
                "config": {"capabilities": {"image_edit": True}},
            }],
            image_edit_default_key: f"{webui.IMAGE_CONNECTION_ID}:gpt-image-2",
            videos_key: [
                {"id": "storyboard", "url": webui.LEGACY_TOOLS_URL, "key": "old-ccr", "config": {"seconds": 4}},
                {"id": "other-video", "url": "https://other.example/v1", "key": "other-provider"},
            ],
            video_default_key: "storyboard:ccr-storyboard-video",
            "video_generation.enable": True,
            "web.search.engine": "external",
            "web.search.external_web_search_url": f"{webui.LEGACY_TOOLS_URL}/search",
            "audio.tts.engine": "openai",
            "audio.tts.openai.api_base_url": webui.LEGACY_TOOLS_URL,
            "audio.tts.openai.api_key": "old-ccr",
        }
        changes = {
            images_key: [
                {**settings[images_key][0], "url": webui.CHAT_API_URL, "key": "new-ccr"},
                settings[images_key][1],
            ],
            webui.IMAGE_EDIT_MIGRATED: True,
            webui.IMAGE_EDIT_ENABLED: True,
            videos_key: [
                {**settings[videos_key][0], "key": "", "config": {"seconds": 4, "enable": False}},
                settings[videos_key][1],
            ],
            video_default_key: "",
            "web.search.engine": webui.SEARCH_ENGINE,
            "web.search.external_web_search_url": "",
            "web.search.external_web_search_api_key": "",
            **webui.tts_settings(),
        }
        with (
            patch.dict(os.environ, {"CCR_CLIENT_KEY": "new-ccr", "CCR_MIGRATE_MEDIA": "true"}),
            patch.object(webui.Config, "get_many", AsyncMock(return_value=deepcopy(settings))) as get_many,
            patch.object(webui.Config, "upsert", AsyncMock()) as upsert,
            patch.object(webui.Users, "get_super_admin_user", AsyncMock(return_value=None)),
        ):
            await webui.sync_runtime_key()
            upsert.assert_awaited_once_with(changes)
            upsert.reset_mock()
            get_many.return_value = {**settings, **changes}
            await webui.sync_runtime_key()
            upsert.assert_not_awaited()

    async def test_enable_ccr_edits_once_using_the_configured_model(self):
        images_key = webui.IMAGE_CONNECTIONS_CONFIG_KEY
        default_key = webui.IMAGE_EDIT_DEFAULT_MODEL_CONFIG_KEY
        connection = {
            "id": webui.IMAGE_CONNECTION_ID, "url": webui.CHAT_API_URL, "key": "same-key",
            "config": {"model_ids": ["custom-image"], "size": "1536x1024", "capabilities": {"image_edit": False}},
        }
        settings = {images_key: [connection], webui.IMAGE_EDIT_ENABLED: False}
        enabled = deepcopy(connection)
        enabled["config"]["capabilities"]["image_edit"] = True
        with (
            patch.dict(os.environ, {"CCR_CLIENT_KEY": "same-key", "CCR_MIGRATE_MEDIA": "true"}),
            patch.object(webui.Config, "get_many", AsyncMock(return_value=deepcopy(settings))) as get_many,
            patch.object(webui.Config, "upsert", AsyncMock()) as upsert,
        ):
            await webui.sync_runtime_key()
            upsert.assert_awaited_once_with({
                images_key: [enabled], webui.IMAGE_EDIT_ENABLED: True, webui.IMAGE_EDIT_MIGRATED: True,
                default_key: f"{webui.IMAGE_CONNECTION_ID}:custom-image",
            })
            upsert.reset_mock()
            get_many.return_value = {**settings, webui.IMAGE_EDIT_MIGRATED: True}
            await webui.sync_runtime_key()
            upsert.assert_not_awaited()

    async def test_image_update_alone_keeps_legacy_quadlet_operational(self):
        images_key = webui.IMAGE_CONNECTIONS_CONFIG_KEY
        settings = {
            images_key: [{"id": webui.IMAGE_CONNECTION_ID, "url": webui.LEGACY_TOOLS_URL, "key": "old-ccr"}],
            "web.search.engine": "external",
            "web.search.external_web_search_url": f"{webui.LEGACY_TOOLS_URL}/search",
            "web.search.external_web_search_api_key": "old-ccr",
        }
        with (
            patch.dict(os.environ, {"CCR_CLIENT_KEY": "new-ccr", "CCR_MIGRATE_MEDIA": ""}),
            patch.object(webui.Config, "get_many", AsyncMock(return_value=deepcopy(settings))),
            patch.object(webui.Config, "upsert", AsyncMock()) as upsert,
        ):
            await webui.sync_runtime_key()
            upsert.assert_awaited_once_with({
                images_key: [{**settings[images_key][0], "key": "new-ccr"}],
                "web.search.external_web_search_api_key": "new-ccr",
            })

    def test_migrate_only_stack_injected_search_and_prompt(self):
        custom_search = {"type": "web_search", "filters": {"allowed_domains": ["example.org"]}}
        model = {"params": {
            "custom_params": {"tools": [{"type": "web_search"}, custom_search]},
            "system": "Custom instructions.\n\n" + webui.PYODIDE_IMAGE_OUTPUT + webui.LEGACY_IMAGE_PROMISE,
        }}
        webui.remove_legacy_model_settings(model)
        self.assertEqual(model["params"]["custom_params"]["tools"], [custom_search])
        self.assertEqual(model["params"]["system"], "Custom instructions.\n\n" + webui.PYODIDE_IMAGE_OUTPUT)


if __name__ == "__main__":
    unittest.main()
