"""Settings and known projects, including those of ZenExport 6.2."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from zenexport.settings import DEFAULTS, Memory


class MemoryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)

    def test_settings_and_projects_survive_a_restart(self):
        memory = Memory(self.folder)
        memory.change({"preview": False, "stl_quality": "low"})
        memory.remember("d1", "cloud-1", "/p/Clamp", "Clamp", 3)
        again = Memory(self.folder)
        self.assertEqual(again.settings, {**DEFAULTS, "preview": False, "stl_quality": "low"})
        record = {"folder": "/p/Clamp", "name": "Clamp", "version": 3}
        self.assertEqual(again.find("d1", None), ("d1", record))
        self.assertEqual(again.find(None, "cloud-1"), ("d1", record))
        self.assertEqual(again.find("d2", None), ("d2", None))

    def test_a_failed_write_keeps_the_running_settings_and_the_old_file(self):
        memory = Memory(self.folder)
        memory.change({"preview": False})
        with patch("zenexport.project.os.replace", side_effect=OSError("disk full")), self.assertRaises(OSError):
            memory.change({"preview": True})
        self.assertFalse(memory.settings["preview"])
        self.assertFalse(Memory(self.folder).settings["preview"])
        self.assertEqual([path.name for path in self.folder.iterdir()], ["zenexport.json"])

    def test_wrong_values_fall_back_to_the_defaults(self):
        (self.folder / "zenexport.json").write_text('{"settings": {"preview": "no", "stl_quality": "ultra"}}')
        self.assertEqual(Memory(self.folder).settings, DEFAULTS)

    def test_a_damaged_file_is_named_and_kept(self):
        (self.folder / "zenexport.json").write_text("{")
        with self.assertRaisesRegex(ValueError, "zenexport.json"):
            Memory(self.folder)
        self.assertEqual((self.folder / "zenexport.json").read_text(), "{")

    def test_settings_and_projects_of_6_2_are_taken_over(self):
        old = {"schema_version": 1, "settings": {"intercept_native_save": False, "prompt_revision_name": False,
                                                 "profile": "cad", "mesh_quality": "medium", "versioned_models": True},
               "contexts": {"context:d1": {"context_id": "d1", "root": "/p/Clamp", "name": "Clamp",
                                           "last_success_manifest": "/p/Clamp/_Info/v14_x/export_manifest.json"},
                            "context:d2": {"context_id": "d2", "root": "/p/New", "name": "New"},
                            "file:cloud-1": {"context_id": "d1", "root": "/p/Clamp", "name": "Clamp"}}}
        path = self.folder / "config.json"
        path.write_text(json.dumps(old))
        memory = Memory(self.folder)
        self.assertEqual(memory.settings, {**DEFAULTS, "save_shortcut": False, "ask_description": False,
                                           "stl_quality": "medium", "keep_stls": True, "export_stls": False,
                                           "export_components": False})
        self.assertEqual(memory.find(None, "cloud-1"),
                         ("d1", {"folder": "/p/Clamp", "name": "Clamp", "version": 14}))
        self.assertEqual(memory.find("d2", None)[1]["version"], 0)
        memory.change({"preview": False})
        self.assertEqual(json.loads(path.read_text()), old)


if __name__ == "__main__":
    unittest.main()
