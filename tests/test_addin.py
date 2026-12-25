"""What the user does in Fusion, against a stand-in for its API."""

import hashlib
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from fakes import Body, Component, Fusion, Occurrence

SAVE, SAVE_AS_NEW, SETTINGS = "ZenExport_Cmd_v5", "ZenExport_ChooseDestination", "ZenExport_Settings"
INSERT = "ZenExport_InsertPart"


class AddinCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        environment = patch.dict(os.environ, {"ZENEXPORT_DATA_DIR": str(self.base / "state")})
        environment.start()
        self.addCleanup(environment.stop)
        self.fusion = Fusion()
        self.module = self.fusion.install()
        self.module.open_folder = Mock()
        self.start()
        self.addCleanup(lambda: self.addin.stop())
        self.project = self.base / "Clamp"

    def start(self):
        self.addin = self.module.ZenExportAddin(None)
        self.addin.start()

    def first_save(self):
        self.fusion.folders, self.fusion.texts = [self.base], [..., ""]
        self.assertTrue(self.fusion.press_save())

    def versions(self, folder="Clamp"):
        cad = self.base / folder / "CAD"
        return sorted(path.name for path in cad.iterdir()) if cad.exists() else []

    def files(self, version="v01"):
        folder = self.project / "CAD" / version
        return {path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()}


class SaveTests(AddinCase):
    def test_the_first_save_asks_where_and_later_saves_do_not(self):
        self.first_save()
        self.assertEqual(self.files(), {"Clamp_v01.f3d", "Clamp_v01.step", "preview.png", "save.json"})
        self.assertTrue((self.project / "Models/Body.stl").is_file())
        self.fusion.texts = ["wider base"]
        self.fusion.press_save()
        self.assertEqual(self.versions(), ["v01", "v02_wider-base"])
        self.assertIn("Clamp", self.fusion.questions[-1])
        self.module.open_folder.assert_called_with(self.project)

    def test_cancelling_any_question_saves_nothing(self):
        for folders, texts in (([None], []), ([self.base], [None]), ([self.base], [..., None])):
            self.fusion.folders, self.fusion.texts = folders, texts
            self.assertTrue(self.fusion.press_save())
            self.assertFalse(self.project.exists())
            self.assertEqual(self.fusion.root.attributes.values, {})

    def test_a_stopped_first_save_forgets_the_project(self):
        self.fusion.stop_at = 1
        self.first_save()
        self.assertFalse(self.project.exists())
        self.assertEqual(self.fusion.root.attributes.values, {})
        self.assertIn("Nothing was saved", self.fusion.messages[-1])
        self.fusion.stop_at = None
        self.first_save()
        self.assertEqual(self.versions(), ["v01"])

    def test_a_failed_save_as_new_project_stays_in_the_old_project(self):
        self.first_save()
        before = dict(self.fusion.root.attributes.values)
        self.fusion.exporter.fail = lambda kind, path: True
        self.fusion.app.activeViewport.saveAsImageFile = lambda *args: False
        self.fusion.folders, self.fusion.texts = [self.base], ["Copy", ""]
        self.fusion.click(SAVE_AS_NEW)
        self.assertIn("translator failed", self.fusion.messages[-1])
        self.assertEqual(self.fusion.root.attributes.values, before)
        self.assertFalse((self.base / "Copy").exists())

    def test_save_as_new_project_starts_an_independent_project(self):
        self.first_save()
        original = self.fusion.root.attributes.itemByName("ZenExport", "ContextId").value
        self.fusion.folders, self.fusion.texts = [self.base], ["Copy", ""]
        self.fusion.click(SAVE_AS_NEW)
        self.fusion.press_save()
        self.assertEqual((self.versions(), self.versions("Copy")), (["v01"], ["v01", "v02"]))
        self.assertNotEqual(self.fusion.root.attributes.itemByName("ZenExport", "ContextId").value, original)

    def test_the_toolbar_button_saves(self):
        self.fusion.folders, self.fusion.texts = [self.base], [..., ""]
        command = self.fusion.click(SAVE)
        self.assertFalse(command.isExecutedWhenPreEmpted)
        self.assertEqual(self.versions(), ["v01"])

    def test_other_documents_and_commands_are_left_to_fusion(self):
        self.fusion.app.activeProduct = None
        self.assertFalse(self.fusion.press_save())
        args = SimpleNamespace(commandId="Extrude", isCanceled=False)
        self.fusion.ui.commandStarting.fire(args)
        self.assertFalse(args.isCanceled)

    def test_a_save_during_a_save_is_ignored(self):
        self.first_save()
        inner = []
        self.fusion.exporter.on_export = lambda path: inner.append(self.fusion.press_save())
        self.fusion.press_save()
        self.assertEqual(self.versions(), ["v01", "v02"])
        self.assertEqual(set(inner), {True})

    def test_another_document_keeps_fusions_save_during_a_save(self):
        self.addin.saving = SimpleNamespace(name="Other")
        self.assertFalse(self.fusion.press_save())
        self.assertEqual(self.versions(), [])

    def test_switching_documents_during_a_save_is_not_mixed_up(self):
        def switch(path):
            self.fusion.app.activeDocument = SimpleNamespace(name="Other")
        self.fusion.exporter.on_export = switch
        self.first_save()
        self.assertEqual(self.files() - {"save.json", "preview.png"}, {"Clamp_v01.f3d"})
        self.assertIn("Another document became active", self.fusion.messages[-1])

    def test_a_never_saved_tab_takes_the_project_name(self):
        self.fusion.folders, self.fusion.texts = [self.base], ["Bracket", ""]
        self.fusion.press_save()
        self.assertEqual(self.fusion.document.name, "Bracket")

    def test_a_cloud_design_keeps_its_name_and_is_known_by_its_file(self):
        self.fusion.open("Clamp v7", cloud_file="cloud-1")
        self.first_save()
        self.assertEqual(self.fusion.document.name, "Clamp v7")
        self.fusion.open("Clamp v8", cloud_file="cloud-1")
        self.fusion.press_save()
        self.assertEqual(self.versions(), ["v01", "v02"])

    def test_a_problem_after_the_save_does_not_look_like_a_failed_save(self):
        self.addin.memory.remember = Mock(side_effect=OSError("disk full"))
        self.first_save()
        self.assertEqual(self.versions(), ["v01"])
        self.assertIn("v01", self.fusion.messages[-1])
        self.assertIn("disk full", self.fusion.messages[-1])


class FileTests(AddinCase):
    def test_stls_are_named_after_component_and_body(self):
        lid, base = Component("Lid", Body("Body1")), Component("Base", Body("Body1"), Body("Ghost", visible=False))
        self.fusion.root.bRepBodies = [Body("Body1"), Body("Pin")]
        self.fusion.root.occurrences = [Occurrence(lid), Occurrence(lid), Occurrence(base),
                                        Occurrence(Component("Hidden", Body("X")), visible=False)]
        self.first_save()
        self.assertEqual({path.name for path in (self.project / "Models").iterdir()},
                         {"Body1.stl", "Pin.stl", "Lid_Body1.stl", "Base_Body1.stl"})
        self.assertEqual({name for name in self.files() if name.startswith("Components/")},
                         {f"Components/{name}/{name}.{kind}" for name in ("Lid", "Base") for kind in ("f3d", "step")})

    def test_a_body_named_like_its_component_is_not_doubled(self):
        axle = Component("Wheel Axle", Body("wheel axle"), Body("Body1"))
        self.fusion.root.bRepBodies = []
        self.fusion.root.occurrences = [Occurrence(axle)]
        self.first_save()
        self.assertEqual({path.name for path in (self.project / "Models").iterdir()},
                         {"wheel axle.stl", "Wheel Axle_Body1.stl"})

    def test_a_long_stl_name_fits_on_disk(self):
        self.fusion.root.bRepBodies = []
        self.fusion.root.occurrences = [Occurrence(Component("τ" * 90, Body("λ" * 90), Body("μ" * 90)))]
        self.first_save()
        self.assertEqual(len(list((self.project / "Models").iterdir())), 2)

    def test_the_stl_of_an_earlier_naming_is_replaced(self):
        self.first_save()
        lid = Occurrence(Component("Lid", *self.fusion.root.bRepBodies))
        self.fusion.root.bRepBodies, self.fusion.root.occurrences = [], [lid]
        self.addin.save_active()
        self.assertEqual({path.name for path in (self.project / "Models").iterdir()}, {"Lid_Body.stl"})

    def test_two_bodies_with_one_name_in_the_same_component(self):
        self.fusion.root.bRepBodies = [Body("Pin"), Body("Pin")]
        self.first_save()
        self.assertEqual({path.name for path in (self.project / "Models").iterdir()}, {"Pin.stl", "Pin__2.stl"})

    def test_different_components_with_one_id_stay_apart(self):
        first, second = Component("Lid", Body("A")), Component("Lid", Body("B"))
        second.id = first.id
        self.fusion.root.occurrences = [Occurrence(first, children=[Occurrence(second)])]
        self.first_save()
        self.assertTrue({"Components/Lid/Lid.f3d", "Components/Lid__2/Lid__2.f3d"} <= self.files())

    def test_stls_are_in_millimetres(self):
        self.first_save()
        stl = next(options for options in self.fusion.exporter.options if options.kind == "stl")
        self.assertEqual((stl.unitType, stl.meshRefinement, stl.sendToPrintUtility), ("mm", "high", False))

    def test_a_complete_component_f3d_counts_although_fusion_reports_failure(self):
        self.fusion.root.occurrences = [Occurrence(Component("Lid", Body("A")))]
        self.fusion.exporter.fail = lambda kind, path: "complete" if path.endswith("Lid.f3d") else False
        self.first_save()
        self.assertIn("Components/Lid/Lid.f3d", self.files())
        self.assertTrue(self.fusion.messages[-1].startswith("Saved"))

    def test_a_failed_file_is_named_with_fusions_reason(self):
        self.fusion.exporter.fail = lambda kind, path: kind == "stl"
        self.addin.memory.settings["show_result"] = False
        self.first_save()
        self.assertTrue(self.fusion.messages[-1].startswith("Incomplete"))
        self.assertIn("STL/Body.stl", self.fusion.messages[-1])
        self.assertIn("translator failed", self.fusion.messages[-1])
        self.assertIn("Models still holds", self.fusion.messages[-1])

    def test_your_own_model_file_is_named_in_the_message(self):
        self.first_save()
        (self.project / "Models/Body.stl").write_text("mine")
        self.fusion.press_save()
        self.assertIn("Body__kept.stl", self.fusion.messages[-1])


class ProjectTests(AddinCase):
    def test_a_reopened_f3d_continues_its_project(self):
        self.first_save()
        self.fusion.open("Clamp_v01", attributes=self.fusion.root.attributes.values)
        self.fusion.press_save()
        self.assertEqual(self.versions(), ["v01", "v02"])

    def test_an_f3d_from_another_computer_continues_where_its_folder_exists(self):
        self.first_save()
        (self.base / "state/zenexport.json").unlink()
        self.addin.stop()
        self.start()
        self.fusion.press_save()
        self.assertEqual(self.versions(), ["v01", "v02"])

    def test_a_design_from_a_fork_version_before_6_1_continues(self):
        (self.project / "Revisions/v05").mkdir(parents=True)
        self.fusion.design.attributes.values = {("ZenExport", "root"): str(self.project),
                                                ("ZenExport", "name"): "Clamp"}
        self.fusion.press_save()
        self.assertEqual(self.versions(), ["v06"])

    def test_cancel_on_a_missing_folder_saves_nothing(self):
        self.first_save()
        self.project.rename(self.base / "Moved")
        self.fusion.confirms = [False]
        self.fusion.press_save()
        self.assertFalse(self.project.exists())
        self.assertEqual(self.versions("Moved"), ["v01"])

    def test_a_renamed_project_is_found_from_the_folder_above(self):
        self.first_save()
        self.project.rename(self.base / "Moved")
        self.fusion.confirms, self.fusion.folders = [True], [self.base]
        self.fusion.press_save()
        self.fusion.press_save()
        self.assertEqual(self.versions("Moved"), ["v01", "v02", "v03"])

    def test_a_lost_project_continues_elsewhere_with_the_next_number(self):
        self.first_save()
        self.fusion.press_save()
        self.project.rename(self.base / "state/gone")
        (self.base / "Drive").mkdir()
        self.fusion.confirms, self.fusion.folders = [True], [self.base / "Drive"]
        self.fusion.press_save()
        self.assertEqual(self.versions("Drive/Clamp"), ["v03"])

    def test_another_designs_folder_is_used_only_when_confirmed(self):
        self.first_save()
        self.project.rename(self.base / "state/gone")
        (self.base / "Other/CAD/v07").mkdir(parents=True)
        for answer, expected in ((False, ["v07"]), (True, ["v07", "v08"])):
            self.fusion.confirms, self.fusion.folders = [True, answer], [self.base / "Other"]
            self.fusion.press_save()
            self.assertEqual(self.versions("Other"), expected)


class InsertTests(AddinCase):
    def insert(self, *names):
        self.fusion.picked = [self.base / name for name in names]
        for path in self.fusion.picked:
            path.write_text("part", encoding="utf-8")
        self.fusion.click(INSERT)
        return [occurrence.component.name for occurrence in self.fusion.root.occurrences]

    def test_parts_are_named_after_their_files_without_the_version(self):
        self.assertEqual(self.insert("Bolt M6.step", "Clamp_v04.f3d", "Knob_latest.f3d", "Nut.STP"),
                         ["Bolt M6", "Clamp", "Knob", "Nut"])
        self.assertEqual(self.fusion.messages, [])

    def test_an_inserted_part_forgets_its_project(self):
        self.fusion.importer.marks = {("ZenExport", "ContextId"): "other", ("ZenExport", "LocalPath"): "/other",
                                      ("ZenExport", "ProjectName"): "Other", ("Vendor", "Part"): "42"}
        self.first_save()
        design_id = self.fusion.root.attributes.itemByName("ZenExport", "ContextId").value
        self.insert("Knob.f3d")
        part = self.fusion.root.occurrences[0].component
        self.assertEqual({key for _, key in part.attributes.values}, {"Part", "Source", "SourceHash"})
        self.assertEqual(self.fusion.root.attributes.itemByName("ZenExport", "ContextId").value, design_id)

    def test_an_inserted_part_remembers_its_file(self):
        self.insert("Knob.step")
        attributes = self.fusion.root.occurrences[0].component.attributes
        self.assertEqual(attributes.itemByName("ZenExport", "Source").value, str(self.base / "Knob.step"))
        self.assertEqual(attributes.itemByName("ZenExport", "SourceHash").value,
                         hashlib.sha256(b"part").hexdigest())

    def test_a_failed_file_is_named_and_the_others_go_in(self):
        self.fusion.importer.fail = {"Bad.step": "InternalValidationError", "Empty.f3d": ""}
        self.assertEqual(self.insert("Bad.step", "Empty.f3d", "Good.step"), ["Good"])
        self.assertIn("Bad.step (InternalValidationError)", self.fusion.messages[-1])
        self.assertIn("Empty.f3d ((3, 'translator failed'))", self.fusion.messages[-1])

    def test_an_inserted_part_is_saved_like_any_component(self):
        self.insert("Knob_v02.f3d")
        self.first_save()
        self.assertLessEqual({"Components/Knob/Knob.f3d", "Components/Knob/Knob.step"}, self.files())
        self.assertTrue((self.project / "Models/Knob_Body1.stl").is_file())

    def test_assembly_and_hybrid_designs_take_parts(self):
        for intent in (1, 2):
            self.fusion.open("Clamp")
            self.fusion.design.designIntent = intent
            self.assertEqual(self.insert("Knob.step"), ["Knob"])

    def test_a_part_design_is_refused_before_choosing_files(self):
        self.fusion.design.designIntent = 0
        self.assertEqual(self.insert("Knob.step"), [])
        self.assertIn("Assembly or Hybrid", self.fusion.messages[-1])

    def test_a_name_fusion_refuses_keeps_the_part(self):
        class Fixed(Component):
            name = property(lambda self: "Bracket (1)", lambda self, value: self.refuse(value))

            def refuse(self, value):
                if value != "start":
                    raise RuntimeError("name in use")

        def insert(options, target):
            target.occurrences.append(Occurrence(Fixed("start")))
            return True
        self.fusion.importer.importToTarget = insert
        self.assertEqual(self.insert("Bracket.step"), ["Bracket (1)"])
        self.assertEqual(self.fusion.messages, [])

    def test_cancel_and_no_design_insert_nothing(self):
        self.assertEqual(self.insert(), [])
        self.assertEqual(self.fusion.messages, [])
        self.fusion.app.activeProduct = None
        self.assertEqual(self.insert("Knob.step"), [])
        self.assertIn("Open a design", self.fusion.messages[-1])


class SettingsTests(AddinCase):
    def test_every_setting_is_in_the_dialog_and_survives_a_restart(self):
        def change(inputs):
            self.assertEqual(set(inputs), set(self.addin.memory.settings))
            inputs["ask_description"].value = False
            inputs["stl_quality"].selectedItem = SimpleNamespace(name="Low")
        self.fusion.click(SETTINGS, change)
        self.addin.stop()
        self.start()
        self.assertFalse(self.addin.memory.settings["ask_description"])
        self.assertEqual(self.addin.memory.settings["stl_quality"], "low")

    def test_the_save_shortcut_can_be_turned_off_without_a_restart(self):
        self.fusion.click(SETTINGS, lambda inputs: setattr(inputs["save_shortcut"], "value", False))
        self.assertFalse(self.fusion.press_save())

    def test_only_the_chosen_files_are_saved(self):
        self.fusion.root.occurrences = [Occurrence(Component("Lid", Body("A")))]
        self.addin.memory.change({"export_step": False, "export_stls": False, "export_components": False,
                                  "preview": False})
        self.first_save()
        self.assertEqual(self.files(), {"Clamp_v01.f3d", "save.json"})
        self.assertFalse((self.project / "Models").exists())

    def test_a_quiet_save(self):
        self.addin.memory.change({"ask_description": False, "show_result": False, "open_folder": False})
        self.first_save()
        self.fusion.questions.clear()
        self.fusion.press_save()
        self.assertEqual((self.fusion.questions, self.fusion.messages), ([], []))
        self.module.open_folder.assert_not_called()

    def test_the_debug_log_is_off_until_ticked(self):
        log = self.base / "state/zenexport.log"
        self.first_save()
        self.assertFalse(log.exists())
        self.fusion.click(SETTINGS, lambda inputs: setattr(inputs["debug_log"], "value", True))
        self.fusion.press_save()
        self.assertIn("v02", log.read_text())


class LifecycleTests(AddinCase):
    def test_stop_removes_every_button_and_handler(self):
        self.assertEqual(set(self.fusion.ui.panel), {SAVE, SAVE_AS_NEW, SETTINGS})
        self.assertEqual(set(self.fusion.ui.insert_panel), {INSERT})
        self.assertEqual(set(self.fusion.ui.assembly_panel), {INSERT})
        self.addin.stop()
        self.assertEqual((self.fusion.ui.insert_panel, self.fusion.ui.assembly_panel), ({}, {}))
        self.assertEqual((self.fusion.ui.panel, self.fusion.ui.commandDefinitions), ({}, {}))
        self.assertFalse(self.fusion.press_save())

    def test_buttons_left_by_a_crash_are_replaced(self):
        self.start()
        self.assertEqual((len(self.fusion.ui.panel), len(self.fusion.ui.insert_panel)), (3, 1))

    def test_insert_part_is_on_the_ribbon_with_an_icon(self):
        for panel in (self.fusion.ui.insert_panel, self.fusion.ui.assembly_panel):
            control = panel[INSERT]
            self.assertTrue(control.isPromoted and control.isPromotedByDefault)
        icons = Path(control.definition.icons)
        self.assertEqual({path.name for path in icons.glob("*.png")},
                         {"16x16.png", "16x16@2x.png", "32x32.png", "32x32@2x.png"})

    def test_insert_part_is_in_the_add_ins_menu_when_fusion_has_no_insert_group(self):
        self.addin.stop()
        del self.fusion.panels["InsertAssemblePanel"]
        self.start()
        self.assertIn(INSERT, self.fusion.ui.insert_panel)
        self.assertNotIn(INSERT, self.fusion.ui.panel)
        self.addin.stop()
        del self.fusion.panels["InsertPanel"]
        self.start()
        self.assertIn(INSERT, self.fusion.ui.panel)

    def test_the_entry_point_starts_reloads_and_stops(self):
        self.addin.stop()
        import ZenExport
        ZenExport.run(None)
        ZenExport.run(None)
        self.assertEqual(self.fusion.messages, [])
        self.assertEqual(len(self.fusion.ui.commandStarting.handlers), 1)
        ZenExport.stop(None)
        self.assertEqual(self.fusion.ui.commandStarting.handlers, [])

    def test_a_damaged_settings_file_is_named_at_the_start(self):
        self.addin.stop()
        (self.base / "state/zenexport.json").write_text("{")
        import ZenExport
        ZenExport.run(None)
        self.assertIn("zenexport.json", self.fusion.messages[-1])

    def test_what_the_version_records(self):
        self.first_save()
        record = json.loads((self.project / "_Info/project.json").read_text())
        self.assertEqual(set(record["stls"]), {"body.stl"})
        self.assertEqual({path.name for path in (self.project / "_Info").iterdir()}, {"project.json"})


if __name__ == "__main__":
    unittest.main()
