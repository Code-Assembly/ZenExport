"""Project folders: versions, Models and moved projects, without Fusion."""

import json
import os
from pathlib import Path
import shutil
import tempfile
from threading import Barrier, Thread
import unittest
from unittest.mock import patch

from zenexport import project
from zenexport.project import File, Project, Stopped, find_moved, safe_name, unique_name, version_number


def writer(text):
    return lambda path: Path(path).write_text(text)


def broken(path):
    Path(path).write_text("half a file")
    raise RuntimeError("translator failed")


def files(*stls, cad="cad"):
    return [File("Clamp.f3d", writer(cad)), *(File(f"STL/{name}.stl", writer(text)) for name, text in stls)]


class ProjectCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.folder = self.base / "Clamp"

    def save(self, *stls, design="d1", plan=None, **options):
        return Project(self.folder).save(design, lambda version: plan or files(*stls), **options)

    def models(self):
        return {path.name: path.read_text() for path in (self.folder / "Models").iterdir()}

    def cad(self):
        return sorted(path.name for path in (self.folder / "CAD").iterdir())


class NameTests(unittest.TestCase):
    def test_names_are_safe_on_every_system(self):
        for name, expected in (("a/b:c", "a_b_c"), (" Lid. ", "Lid"), ("con", "_con"), ("COM1.x", "_COM1.x"),
                               ("console", "console"), ("τρύπες M6", "τρύπες M6"), ("..", "Unnamed"),
                               (".hidden", "hidden"), ("x" * 150, "x" * 100)):
            self.assertEqual(safe_name(name), expected)

    def test_names_that_differ_only_in_case_get_a_number(self):
        used = set()
        self.assertEqual([unique_name(name, used) for name in ("Lid", "lid", "LID")], ["Lid", "lid__2", "LID__3"])

    def test_version_numbers(self):
        for name, expected in (("v07", 7), ("v12_M6-holes", 12), ("V3 old", 3), ("v8engine", None), ("Lid", None)):
            self.assertEqual(version_number(name), expected)


class VersionTests(ProjectCase):
    def test_versions_are_numbered_and_named_after_their_description(self):
        self.save()
        self.save(description="M6 holes / wider: base")
        self.assertEqual(self.cad(), ["v01", "v02_M6-holes-_-wider_-base"])
        report = json.loads((self.folder / "CAD/v02_M6-holes-_-wider_-base/save.json").read_text())
        self.assertEqual((report["version"], report["description"], report["design"], report["files"]),
                         ("v02", "M6 holes / wider: base", "d1", ["Clamp.f3d"]))

    def test_the_whole_description_is_kept_when_the_folder_name_is_shortened(self):
        folder = self.save(description="x" * 90).folder
        self.assertEqual(len(folder.name), len("v01_") + 60)
        self.assertEqual(json.loads((folder / "save.json").read_text())["description"], "x" * 90)

    def test_numbering_continues_after_every_earlier_layout(self):
        for number, path in enumerate(("CAD/v04", "Revisions/v06 old", "_Info/version_reservations/v08",
                                       "Models/v10_x", "Revisions/_Info/version_reservations/v12"), 1):
            (self.folder / path).mkdir(parents=True)
            self.assertEqual(self.save().folder.name, f"v{int(path.split('v')[-1][:2]) + 1:02d}", number)

    def test_numbering_continues_after_the_last_known_version(self):
        self.assertEqual(self.save(after=14).folder.name, "v15")

    def test_a_body_named_like_a_version_does_not_change_the_numbering(self):
        self.save(("V8 engine", "a"))
        self.assertEqual(self.save(("V8 engine", "a")).folder.name, "v02")

    def test_saves_at_the_same_moment_get_different_numbers(self):
        barrier, folders = Barrier(6), []

        def save(index):
            barrier.wait()
            folders.append(self.save(description=f"change {index}").folder.name)
        threads = [Thread(target=save, args=(index,)) for index in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual({version_number(name) for name in folders}, set(range(1, 7)))

    def test_a_stopped_first_save_leaves_nothing_behind(self):
        with self.assertRaises(Stopped):
            self.save(("Lid", "a"), progress=lambda index, total, path: index < 1)
        self.assertFalse(self.folder.exists())

    def test_a_stopped_save_changes_nothing(self):
        self.save(("Lid", "old"))
        with self.assertRaises(Stopped):
            self.save(("Lid", "new"), progress=lambda index, total, path: index < 1)
        self.assertEqual((self.cad(), self.models()), (["v01"], {"Lid.stl": "old"}))
        self.assertEqual(self.save(("Lid", "new")).folder.name, "v02")

    def test_a_save_without_any_file_is_an_error(self):
        with self.assertRaisesRegex(RuntimeError, "translator failed"):
            self.save(plan=[File("Clamp.f3d", broken)])
        self.assertFalse(self.folder.exists())

    def test_an_unfinished_version_from_a_crash_is_removed_only_when_old(self):
        hidden = self.folder / "CAD/.v03-saving"
        hidden.mkdir(parents=True)
        self.assertEqual(self.save().folder.name, "v04")
        self.assertTrue(hidden.exists())
        with patch.object(project, "ABANDONED_AFTER", -1):
            self.save()
        self.assertFalse(hidden.exists())


class FailureTests(ProjectCase):
    def test_a_failed_file_is_reported_and_its_remains_are_removed(self):
        result = self.save(plan=[File("Clamp.f3d", writer("cad")), File("Clamp.step", broken)])
        self.assertEqual(result.failures, {"Clamp.step": "translator failed"})
        self.assertFalse((result.folder / "Clamp.step").exists())
        self.assertIn("Clamp.step", json.loads((result.folder / "save.json").read_text())["failed"])

    def test_an_empty_or_missing_file_is_a_failure(self):
        result = self.save(plan=[*files(), File("a.step", writer("")), File("b.step", lambda path: None)])
        self.assertEqual(set(result.failures), {"a.step", "b.step"})

    def test_a_failed_preview_does_not_make_the_version_incomplete(self):
        self.assertEqual(self.save(plan=[*files(), File("preview.png", broken, required=False)]).failures, {})

    def test_models_keep_their_stls_when_one_stl_fails(self):
        self.save(("Lid", "old"), ("Pin", "old"))
        result = self.save(plan=[*files(("Lid", "new")), File("STL/Pin.stl", broken)])
        self.assertFalse(result.models_updated)
        self.assertEqual(self.models(), {"Lid.stl": "old", "Pin.stl": "old"})
        self.assertEqual((result.folder / "STL/Lid.stl").read_text(), "new")

    def test_a_cad_failure_does_not_hold_the_stls_back(self):
        result = self.save(plan=[*files(("Lid", "new")), File("Clamp.step", broken)])
        self.assertTrue(result.models_updated)
        self.assertEqual(self.models(), {"Lid.stl": "new"})

    def test_a_problem_in_models_is_reported_and_the_version_is_kept(self):
        self.folder.mkdir()
        (self.folder / "Models").write_text("not a folder")
        result = self.save(("Lid", "new"))
        self.assertIn("Models", result.failures)
        self.assertEqual((result.folder / "STL/Lid.stl").read_text(), "new")

    def test_a_damaged_project_record_is_named(self):
        self.save()
        (self.folder / "_Info/project.json").write_text("{")
        with self.assertRaisesRegex(ValueError, "project.json"):
            self.save()


class ModelsTests(ProjectCase):
    def test_models_hold_only_the_latest_stls(self):
        self.save(("Lid", "1"), ("Pin", "1"))
        result = self.save(("Lid", "2"), ("Base", "2"))
        self.assertEqual(self.models(), {"Lid.stl": "2", "Base.stl": "2"})
        self.assertFalse((result.folder / "STL").exists())

    def test_every_version_can_keep_its_stls(self):
        self.save(("Lid", "1"), keep_stls=True)
        self.save(("Lid", "2"), keep_stls=True)
        self.assertEqual((self.folder / "CAD/v01/STL/Lid.stl").read_text(), "1")
        self.assertEqual(self.models(), {"Lid.stl": "2"})

    def test_your_files_are_never_overwritten_or_deleted(self):
        self.save(("Lid", "1"), ("Pin", "1"))
        models = self.folder / "Models"
        (models / "Lid.stl").write_text("repaired by hand")
        (models / "Pin.stl").write_text("scaled")
        (models / "Mine.stl").write_text("mine")
        (models / "notes").mkdir()
        result = self.save(("Lid", "2"))
        self.assertEqual(result.kept, ["Lid__kept.stl"])
        (models / "notes").rmdir()
        self.assertEqual(self.models(), {"Lid.stl": "2", "Lid__kept.stl": "repaired by hand", "Pin.stl": "scaled",
                                         "Mine.stl": "mine"})
        (models / "Lid.stl").write_text("again")
        self.assertEqual(self.save(("Lid", "3")).kept, ["Lid__kept__2.stl"])

    def test_two_designs_in_one_project_leave_each_others_stls(self):
        self.save(("Lid", "1"), design="d1")
        self.save(("Base", "1"), design="d2")
        self.save(("Handle", "2"), design="d1")
        self.assertEqual(self.models(), {"Handle.stl": "2", "Base.stl": "1"})

    def test_a_save_without_stls_leaves_models_alone(self):
        self.save(("Lid", "1"))
        self.save()
        self.assertEqual(self.models(), {"Lid.stl": "1"})


class LatestTests(ProjectCase):
    def setUp(self):
        super().setUp()
        self.link = self.folder / "Clamp_latest.f3d"

    def save(self, cad="cad", write=None, **options):
        def plan(version):
            return [File(f"Clamp_{version}.f3d", write or writer(cad)), File("Lid.step", writer("step"))]
        return Project(self.folder).save("d1", plan, **options)

    def test_the_link_opens_the_newest_f3d(self):
        self.save("first")
        self.save("second", description="M6 holes")
        self.assertEqual(self.link.read_text(), "second")
        self.assertEqual(Path(os.readlink(self.link)), Path("CAD/v02_M6-holes/Clamp_v02.f3d"))
        self.assertEqual({path.name for path in self.folder.iterdir()}, {"CAD", "_Info", self.link.name})

    def test_the_link_survives_moving_the_project(self):
        self.save("first")
        moved = self.folder.rename(self.base / "Old clamp")
        self.assertEqual((moved / self.link.name).read_text(), "first")

    def test_a_failed_f3d_leaves_the_link_on_the_last_good_one(self):
        self.save("first")
        self.assertIn("Clamp_v02.f3d", self.save(write=broken).failures)
        self.assertEqual(self.link.read_text(), "first")

    def test_a_link_under_the_projects_old_name_is_replaced(self):
        self.save("first")
        self.link.rename(self.folder / "Old_latest.f3d")
        self.save("second")
        self.assertEqual([path.name for path in self.folder.glob("*.f3d")], [self.link.name])

    def test_the_users_own_file_and_link_are_kept(self):
        mine = self.base / "mine.f3d"
        mine.write_text("mine")
        for create in (lambda: self.link.write_text("mine"), lambda: self.link.symlink_to(mine)):
            self.folder.mkdir(exist_ok=True)
            create()
            self.assertEqual(self.save("new").failures, {})
            self.assertEqual(self.link.read_text(), "mine")
            self.link.unlink()

    def test_a_disk_without_links_still_gets_a_good_save(self):
        with patch.object(project.os, "symlink", side_effect=OSError("not permitted")):
            result = self.save()
        self.assertEqual(result.failures, {})
        self.assertEqual({path.name for path in self.folder.iterdir()}, {"CAD", "_Info"})


class LatestPreviewTests(ProjectCase):
    def setUp(self):
        super().setUp()
        self.picture = self.folder / "Clamp_latest.png"

    def save(self, picture, name="Clamp"):
        def plan(version):
            return [File(f"{name}_{version}.f3d", writer("cad")), File("preview.png", picture, required=False)]
        return Project(self.folder).save("d1", plan)

    def pictures(self):
        return {path.name: path.read_text() for path in self.folder.glob("*.png")}

    def test_the_newest_preview_is_copied(self):
        self.save(writer("first"))
        result = self.save(writer("second"))
        self.assertEqual(self.pictures(), {"Clamp_latest.png": "second"})
        self.assertFalse(self.picture.is_symlink())
        self.assertEqual((result.folder / "preview.png").read_text(), "second")

    def test_a_failed_preview_leaves_the_last_one(self):
        self.save(writer("first"))
        self.save(broken)
        self.assertEqual(self.pictures(), {"Clamp_latest.png": "first"})

    def test_it_is_still_replaced_after_its_version_is_deleted(self):
        shutil.rmtree(self.save(writer("first")).folder)
        self.save(writer("second"))
        self.assertEqual(self.pictures(), {"Clamp_latest.png": "second"})

    def test_it_is_still_replaced_after_a_failed_copy(self):
        self.save(writer("first"))
        with patch.object(project.shutil, "copyfile", side_effect=OSError("disk full")):
            self.assertEqual(self.save(writer("second")).failures, {})
        self.assertEqual(self.pictures(), {"Clamp_latest.png": "first"})
        self.save(writer("third"))
        self.assertEqual(self.pictures(), {"Clamp_latest.png": "third"})

    def test_the_users_own_picture_is_kept(self):
        self.save(writer("first"))
        self.picture.write_text("mine")
        self.save(writer("second"))
        self.assertEqual(self.pictures(), {"Clamp_latest.png": "mine"})

    def test_one_under_the_projects_old_name_is_replaced(self):
        self.save(writer("first"), name="Old")
        (self.folder / "Mine_latest.png").write_text("mine")
        self.save(writer("second"))
        self.assertEqual(self.pictures(), {"Clamp_latest.png": "second", "Mine_latest.png": "mine"})


class MovedTests(ProjectCase):
    def test_a_renamed_project_is_found_from_its_folder_or_the_one_above(self):
        self.save()
        moved = self.folder.rename(self.base / "Old clamp")
        self.assertEqual(find_moved(moved, "Clamp", "d1"), (moved, True))
        self.assertEqual(find_moved(self.base, "Clamp", "d1"), (moved, True))

    def test_another_place_gets_a_new_project_folder(self):
        self.assertEqual(find_moved(self.base, "Clamp", "d1"), (self.folder, True))

    def test_another_designs_versions_need_a_confirmation(self):
        self.save(design="d2")
        self.assertEqual(find_moved(self.base, "Clamp", "d1"), (self.folder, False))
        self.assertEqual(find_moved(self.folder, "Clamp", "d1"), (self.folder, False))

    def test_two_copies_are_not_guessed_between(self):
        self.save()
        self.folder.rename(self.base / "A")
        self.save()
        self.folder.rename(self.base / "B")
        self.assertEqual(find_moved(self.base, "Clamp", "d1"), (self.folder, True))

    def test_unreadable_neighbours_are_skipped(self):
        for name, text in (("X", "{"), ("Y", "{}"), ("Z", "[]")):
            (self.base / name / "_Info").mkdir(parents=True)
            (self.base / name / "_Info/project.json").write_text(text)
        self.assertEqual(find_moved(self.base, "Clamp", "d1"), (self.folder, True))


if __name__ == "__main__":
    unittest.main()
