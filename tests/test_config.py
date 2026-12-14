import tempfile
import unittest
from pathlib import Path

from nexus.config import ConfigStore


class ConfigStoreTests(unittest.IsolatedAsyncioTestCase):
    async def test_updates_persist_and_are_isolated_by_guild(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "config.db")
            store = ConfigStore(path)
            await store.initialize()
            await store.update(100, "antispam", enabled=True, max_messages=9)

            restored = ConfigStore(path)
            await restored.initialize()
            self.assertTrue(restored.get(100, "antispam")["enabled"])
            self.assertEqual(restored.get(100, "antispam")["max_messages"], 9)
            self.assertFalse(restored.get(200, "antispam")["enabled"])

    async def test_antinuke_restoration_records_survive_restart(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "config.db")
            store = ConfigStore(path)
            await store.initialize()
            action_id = await store.create_antinuke_action(
                guild_id=101,
                member_id=202,
                role_ids=[303, 404],
                previous_timeout_until=None,
                quarantine_role_id=505,
                mode="quarantine",
                reason="demasiados canales",
            )

            restored_store = ConfigStore(path)
            await restored_store.initialize()
            action = await restored_store.get_antinuke_action(action_id)
            self.assertEqual(action["role_ids"], [303, 404])
            self.assertEqual(action["mode"], "quarantine")
            self.assertEqual(len(await restored_store.pending_antinuke_actions()), 1)

            await restored_store.mark_antinuke_action_restored(action_id)
            self.assertEqual(await restored_store.pending_antinuke_actions(), [])

    async def test_global_whitelist_persists_across_restart(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "config.db")
            store = ConfigStore(path)
            await store.initialize()
            await store.set_global_trusted_users([101, 202, 101])

            restored_store = ConfigStore(path)
            await restored_store.initialize()
            self.assertEqual(restored_store.global_trusted_users(), {101, 202})
            await restored_store.set_global_trusted_users([202])
            self.assertEqual(restored_store.global_trusted_users(), {202})


if __name__ == "__main__":
    unittest.main()
