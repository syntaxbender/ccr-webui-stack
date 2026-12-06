import os
import unittest
from copy import deepcopy
from unittest.mock import AsyncMock, patch

import configure_webui as webui


class RuntimeKeySync(unittest.IsolatedAsyncioTestCase):
    async def test_rotation_updates_only_managed_destinations(self):
        settings = {
            "openai.api_base_urls": ["https://other.example/v1", f"{webui.CHAT_API_URL}/", webui.CHAT_API_URL],
            "openai.api_keys": ["other-provider-fixture", "old-ccr-fixture", "separate-ccr-fixture"],
            webui.IMAGE_CONNECTIONS_CONFIG_KEY: [
                {"id": webui.IMAGE_CONNECTION_ID, "url": webui.TOOLS_URL, "key": "old-ccr-fixture"},
                {"id": "other-images", "url": "https://other.example/v1", "key": "other-provider-fixture"},
                {"id": "ccr-fast-image", "url": webui.TOOLS_URL, "key": "old-ccr-fixture"},
            ],
            webui.VIDEO_CONNECTIONS_CONFIG_KEY: [
                {"id": webui.VIDEO_CONNECTION_ID, "url": webui.TOOLS_URL, "key": "old-ccr-fixture"},
            ],
            "web.search.engine": "external",
            "web.search.external_web_search_url": f"{webui.TOOLS_URL}/search",
            "web.search.external_web_search_api_key": "old-ccr-fixture",
            "audio.tts.engine": "openai",
            "audio.tts.openai.api_base_url": webui.TOOLS_URL,
            "audio.tts.openai.api_key": "old-ccr-fixture",
        }
        expected = deepcopy(settings)
        expected["openai.api_keys"][1] = "new-ccr-fixture"
        expected[webui.IMAGE_CONNECTIONS_CONFIG_KEY][0]["key"] = "new-ccr-fixture"
        expected[webui.IMAGE_CONNECTIONS_CONFIG_KEY][2]["key"] = "new-ccr-fixture"
        expected[webui.VIDEO_CONNECTIONS_CONFIG_KEY][0]["key"] = "new-ccr-fixture"
        expected["web.search.external_web_search_api_key"] = "new-ccr-fixture"
        expected["audio.tts.openai.api_key"] = "new-ccr-fixture"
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


if __name__ == "__main__":
    unittest.main()
