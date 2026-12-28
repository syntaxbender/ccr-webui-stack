"""Exercise the WebUI permission store against a disposable SQLite database."""
import asyncio
import os
import tempfile
from unittest.mock import AsyncMock, patch


async def verify():
    import configure_webui as webui
    from open_webui.utils.access_control import has_connection_access

    admin = await webui.Users.insert_new_user("owner", "Owner", "owner@example.org", role="admin")
    viewer = await webui.Users.insert_new_user("viewer", "Viewer", "viewer@example.org", role="user")
    shared = await webui.Users.insert_new_user("shared", "Shared", "shared@example.org", role="user")
    catalog = {webui.BASE_MODEL: {"id": webui.BASE_MODEL}}
    with patch.object(webui, "read_catalog", AsyncMock(return_value=catalog)):
        await webui.configure(browser_features=True)
        models = await webui.Models.get_all_models()
        assert {model.id for model in models} == {webui.BASE_MODEL, webui.MODEL_ID, *webui.PRESETS}
        assert all(not model.access_grants for model in models)
        images = await webui.Config.get(webui.IMAGE_CONNECTIONS_CONFIG_KEY)
        assert await has_connection_access(admin, images[0], set())
        assert not await has_connection_access(viewer, images[0], set())

        grants = [
            {"principal_type": "user", "principal_id": principal, "permission": "read"}
            for principal in ("*", shared.id)
        ]
        images[0]["config"]["access_grants"] = grants
        await webui.Config.upsert({webui.IMAGE_CONNECTIONS_CONFIG_KEY: images})
        for model in models:
            await webui.AccessGrants.set_access_grants("model", model.id, grants)

        await webui.restrict_existing_access()
        await webui.restrict_existing_access()
        image = (await webui.Config.get(webui.IMAGE_CONNECTIONS_CONFIG_KEY))[0]
        assert not await has_connection_access(viewer, image, set())
        assert await has_connection_access(shared, image, set())
        for model in models:
            current = await webui.Models.get_model_by_id(model.id)
            assert [grant.principal_id for grant in current.access_grants] == [shared.id]
    print("Verified private defaults, wildcard removal and preserved shares on a second run.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        db = f"sqlite:///{directory}/webui.db"
        os.environ.update(
            DATA_DIR=directory, DATABASE_URL=db, DATABASE_MIGRATION_URL=db, DATABASE_HOST="",
            WEBUI_SECRET_KEY="test-only", CCR_CLIENT_KEY="test-only", OFFLINE_MODE="true",
        )
        asyncio.run(verify())
