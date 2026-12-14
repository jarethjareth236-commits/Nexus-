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


if __name__ == "__main__":
    unittest.main()
