"""Tests for the one-click sensor installer (fake Deadlock folders, no game needed)."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import sensor_install
from app.sensor_install import (
    BASE_BLOCK,
    ADDON_BLOCK,
    TOP_BAR_NEEDLE,
    choose_sensor_slot,
    enable_gameinfo,
    find_deadlock_dir,
    has_addon_lines,
    install_sensor,
    normalize_deadlock_dir,
    parse_library_folders,
    patch_gameinfo_bytes,
)

SENSOR_BYTES = b"fake-sensor who_sensor citadel_hud_top_bar"
OTHER_PAK = b"unrelated mod"
# Current Deadlock builds ship gameinfo.gi with LF line endings and spaces, and
# already mount citadel/addons with Mod/Write access.
MODERN_STOCK_GAMEINFO = (
    b'"FileSystem"\n{\n\t"SearchPaths"\n\t{\n'
    b"\t\t\tGame\t\tcitadel/grimoire\n"
    b"\t\t\tGame\t\tcitadel/addons\n"
    b"            // These currently hold localized images containing text, so they need to follow the UI language, not the audio language.\n"
    b'            Mod   "citadel"\n'
    b'            Write "citadel"\n'
    b'            Game  "citadel/custom"\n'
    b'            Game  "citadel"\n'
    b'            Game  "core"\n'
    b"\t\t\tMod\t\tcore\n"
    b"\t\t\tWrite\t\tcore\n"
    b"\t\t}\n}\n"
)


def make_modern_lf_gameinfo_without_addons() -> bytes:
    return (
        b'"FileSystem"\n{\n\t"SearchPaths"\n\t{\n'
        b"\t\t\tGame\t\tcitadel\n"
        b"\t\t\tGame\t\tcore\n"
        b"            // These currently hold localized images containing text, so they need to follow the UI language, not the audio language.\n"
        b"\t\t}\n}\n"
    )


def make_gameinfo() -> bytes:
    return (
        b'"FileSystem"\r\n{\r\n\t"SearchPaths"\r\n\t{\r\n'
        + BASE_BLOCK
        + b"\r\n"
        + b"\t\t// These currently hold the longest harmless comment line that the installer can trim safely\r\n"
        + b"\t}\r\n}\r\n"
    )


class SensorInstallTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.data_dir = self.tmp / "data"
        patcher = mock.patch.dict(os.environ, {"DT_DATA_DIR": str(self.data_dir)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.root = self.tmp / "Deadlock"
        self.addons = self.root / "game" / "citadel" / "addons"
        self.addons.mkdir(parents=True)
        self.gameinfo = self.root / "game" / "citadel" / "gameinfo.gi"
        self.gameinfo.write_bytes(make_gameinfo())
        self.source = self.tmp / "WhoSensor.vpk"
        self.source.write_bytes(SENSOR_BYTES)

    def _install(self):
        with mock.patch.object(sensor_install, "is_deadlock_running", return_value=False):
            return install_sensor(self.root, source_vpk=self.source)

    # ---- gameinfo -----------------------------------------------------------

    def test_patch_gameinfo_preserves_size_and_is_idempotent(self) -> None:
        original = make_gameinfo()
        patched = patch_gameinfo_bytes(original)
        self.assertEqual(len(patched), len(original))
        self.assertIn(ADDON_BLOCK, patched)
        self.assertTrue(has_addon_lines(patched))
        self.assertEqual(patch_gameinfo_bytes(patched), patched)

    def test_patch_gameinfo_rejects_unknown_layout(self) -> None:
        with self.assertRaises(ValueError):
            patch_gameinfo_bytes(b"no search paths here")

    def test_modern_stock_gameinfo_is_already_enabled(self) -> None:
        self.assertTrue(has_addon_lines(MODERN_STOCK_GAMEINFO))
        self.assertEqual(patch_gameinfo_bytes(MODERN_STOCK_GAMEINFO), MODERN_STOCK_GAMEINFO)

    def test_patch_modern_lf_gameinfo_without_addons(self) -> None:
        original = make_modern_lf_gameinfo_without_addons()
        patched = patch_gameinfo_bytes(original)
        self.assertEqual(len(patched), len(original))
        self.assertTrue(has_addon_lines(patched))
        self.assertNotIn(b"\r\n", patched)
        self.assertIn(b'Game\t\tcitadel/addons\n', patched)
        self.assertIn(b'Mod\t\tcitadel\n', patched)
        self.assertIn(b'Write\t\tcitadel\n', patched)
        self.assertEqual(patch_gameinfo_bytes(patched), patched)

    def test_commented_out_addon_lines_are_not_treated_as_enabled(self) -> None:
        commented = (
            b"// Mod citadel\n"
            b"// Write citadel\n"
            b"// Game citadel/addons\n"
        )
        self.assertFalse(has_addon_lines(commented))

    def test_enable_gameinfo_creates_backup_and_keeps_size(self) -> None:
        original = self.gameinfo.read_bytes()
        result = enable_gameinfo(self.gameinfo)
        self.assertTrue(result["ok"])
        self.assertTrue(result["changed"])
        self.assertEqual(len(self.gameinfo.read_bytes()), len(original))
        backup = Path(result["backup"])
        self.assertTrue(backup.is_file())
        self.assertEqual(backup.read_bytes(), original)
        again = enable_gameinfo(self.gameinfo)
        self.assertTrue(again["ok"])
        self.assertFalse(again["changed"])

    # ---- locating Deadlock --------------------------------------------------

    def test_normalize_accepts_root_game_citadel_and_addons(self) -> None:
        for value in (self.root, self.root / "game", self.root / "game" / "citadel", self.addons):
            self.assertEqual(normalize_deadlock_dir(value), self.root)
        self.assertIsNone(normalize_deadlock_dir(self.tmp / "nope"))

    def test_find_deadlock_dir_from_libraryfolders(self) -> None:
        steam = self.tmp / "Steam"
        library = self.tmp / "OtherLibrary"
        deadlock = library / "steamapps" / "common" / "Deadlock"
        (deadlock / "game" / "citadel").mkdir(parents=True)
        (deadlock / "game" / "citadel" / "gameinfo.gi").write_bytes(make_gameinfo())
        (steam / "steamapps").mkdir(parents=True)
        vdf = (
            '"libraryfolders"\r\n{\r\n'
            '\t"0"\r\n\t{\r\n\t\t"path"\t\t"' + str(steam).replace("\\", "\\\\") + '"\r\n\t}\r\n'
            '\t"1"\r\n\t{\r\n\t\t"path"\t\t"' + str(library).replace("\\", "\\\\") + '"\r\n\t}\r\n'
            "}\r\n"
        )
        (steam / "steamapps" / "libraryfolders.vdf").write_text(vdf, encoding="utf-8")
        self.assertEqual(parse_library_folders(vdf), [str(steam), str(library)])
        found = find_deadlock_dir([steam])
        self.assertEqual(found, deadlock)

    # ---- pak selection and copying -----------------------------------------

    def test_install_into_clean_folder(self) -> None:
        result = self._install()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["pak_name"], "pak01_dir.vpk")
        self.assertTrue(result["installed"])
        self.assertEqual((self.addons / "pak01_dir.vpk").read_bytes(), SENSOR_BYTES)
        self.assertTrue(has_addon_lines(self.gameinfo.read_bytes()))
        self.assertEqual(len(self.gameinfo.read_bytes()), len(make_gameinfo()))
        self.assertFalse(result["warning"])

        again = self._install()
        self.assertTrue(again["ok"], again)
        self.assertFalse(again["installed"])
        self.assertEqual(again["pak_name"], "pak01_dir.vpk")
        self.assertEqual(len(list(self.addons.glob("pak*_dir.vpk"))), 1)

    def test_install_uses_free_number_below_conflicting_layout_mod(self) -> None:
        (self.addons / "pak01_dir.vpk").write_bytes(OTHER_PAK)
        (self.addons / "pak04_dir.vpk").write_bytes(b"qol " + TOP_BAR_NEEDLE)
        result = self._install()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["pak_name"], "pak02_dir.vpk")
        self.assertEqual((self.addons / "pak04_dir.vpk").read_bytes(), b"qol " + TOP_BAR_NEEDLE)
        self.assertEqual((self.addons / "pak01_dir.vpk").read_bytes(), OTHER_PAK)
        self.assertIn("pak04_dir.vpk", result["warning"])

    def test_conflict_when_lowest_layout_mod_is_pak01(self) -> None:
        (self.addons / "pak01_dir.vpk").write_bytes(b"qol " + TOP_BAR_NEEDLE)
        before = self.gameinfo.read_bytes()
        result = self._install()
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "pak_conflict")
        self.assertIn("pak01_dir.vpk", result["message"])
        self.assertEqual(sorted(p.name for p in self.addons.glob("pak*_dir.vpk")), ["pak01_dir.vpk"])
        self.assertEqual(self.gameinfo.read_bytes(), before)

    def test_existing_effective_sensor_is_left_untouched(self) -> None:
        # Like the user-specific QOL-merged sensor: pak02 has both the sensor and
        # a top bar, and overrides the QOL pak04.
        merged = b"qol-merged who_sensor citadel_hud_top_bar"
        (self.addons / "pak02_dir.vpk").write_bytes(merged)
        (self.addons / "pak04_dir.vpk").write_bytes(b"qol " + TOP_BAR_NEEDLE)
        result = self._install()
        self.assertTrue(result["ok"], result)
        self.assertFalse(result["installed"])
        self.assertEqual(result["pak_name"], "pak02_dir.vpk")
        self.assertEqual((self.addons / "pak02_dir.vpk").read_bytes(), merged)
        self.assertFalse(result["warning"])

    def test_overridden_sensor_gets_a_lower_free_slot(self) -> None:
        (self.addons / "pak04_dir.vpk").write_bytes(b"qol " + TOP_BAR_NEEDLE)
        (self.addons / "pak08_dir.vpk").write_bytes(b"old who_sensor citadel_hud_top_bar")
        result = self._install()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["pak_name"], "pak01_dir.vpk")
        self.assertTrue(result["installed"])
        self.assertEqual((self.addons / "pak08_dir.vpk").read_bytes(), b"old who_sensor citadel_hud_top_bar")

    def test_choose_slot_prefers_lowest_free_number(self) -> None:
        paks = [
            {"name": "pak01_dir.vpk", "number": 1, "has_top_bar": False, "has_sensor": False},
            {"name": "pak03_dir.vpk", "number": 3, "has_top_bar": True, "has_sensor": False},
        ]
        choice = choose_sensor_slot(paks)
        self.assertEqual(choice["action"], "install")
        self.assertEqual(choice["number"], 2)

    def test_running_game_refuses_install(self) -> None:
        with mock.patch.object(sensor_install, "is_deadlock_running", return_value=True):
            result = install_sensor(self.root, source_vpk=self.source)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "game_running")
        self.assertEqual(list(self.addons.glob("pak*_dir.vpk")), [])

    def test_permission_error_requests_elevation_and_cleans_temp(self) -> None:
        with mock.patch.object(sensor_install, "is_deadlock_running", return_value=False), mock.patch.object(
            sensor_install.os, "replace", side_effect=PermissionError("denied")
        ):
            result = install_sensor(self.root, source_vpk=self.source)
        self.assertFalse(result["ok"])
        self.assertTrue(result.get("need_elevation"))
        self.assertEqual(list(self.addons.glob("pak*")), [])

    def test_missing_sensor_vpk_is_reported(self) -> None:
        result = install_sensor(self.root, source_vpk=self.tmp / "missing.vpk")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "sensor_vpk_missing")

    def test_deadlock_not_found_is_reported(self) -> None:
        result = install_sensor(self.tmp / "no-deadlock", source_vpk=self.source)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "deadlock_not_found")

    # ---- elevation helper and CLI ------------------------------------------

    def test_cancelled_uac_is_reported(self) -> None:
        with mock.patch.object(sensor_install, "_run_elevated", return_value=(-1, 1223)):
            result = sensor_install.run_elevated_install(self.root)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "cancelled")

    def test_cli_install_sensor_writes_result_file(self) -> None:
        from app.__main__ import main

        result_path = self.tmp / "install-result.json"
        with mock.patch.object(sensor_install, "is_deadlock_running", return_value=False):
            code = main(
                [
                    "--install-sensor",
                    "--deadlock-dir",
                    str(self.root),
                    "--install-result",
                    str(result_path),
                ]
            )
        self.assertEqual(code, 0)
        data = json.loads(result_path.read_text(encoding="utf-8"))
        self.assertTrue(data["ok"], data)
        self.assertEqual(data["pak_name"], "pak01_dir.vpk")
        self.assertTrue((self.addons / "pak01_dir.vpk").is_file())


if __name__ == "__main__":
    unittest.main()
