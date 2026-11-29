"""Tests for Midna 3-way Pack/Actor conflict logic, Vanilla Playthrough checkbox, direct Longshot binary launch, and HUD overlay toggles."""

import os
import stat
import tempfile

import byml
import oead
import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from oot_rando.gui_qt.game_overlay_qt import _HudCanvas
from oot_rando.gui_qt.overlay_options_dialog_qt import OverlayOptionsDialog
from oot_rando.gui_qt.state import QtAppState
from oot_rando.midnas_devotion.core.config import AppConfig, StandaloneMod
from oot_rando.midnas_devotion.core.formats import (
    _merge_bgyml_three_way,
    analyze_actor_pack_compatibility,
)
from oot_rando.tracker import game_overlay


def _ensure_qapp():
    return QApplication.instance() or QApplication([])


def _build_sarc(entries: dict[str, bytes]) -> bytes:
    w = oead.SarcWriter(endian=oead.Endianness.Little)
    for k, v in entries.items():
        w.files[k] = v
    _, raw = w.write()
    return bytes(raw)


def _build_bgyml(doc: dict) -> bytes:
    return bytes(byml.Writer(doc, be=False, version=7).get_bytes())


def test_recursive_bgyml_three_way_preserves_nested_components_and_detects_real_conflicts():
    base_bgyml = _build_bgyml(
        {
            "Components": {
                "ModelInfoRef": "Work/Component/ModelInfo/Player_Child.bgyml",
                "ConditionParamRef": "Work/Component/ConditionParam/Player_Child.bgyml",
            }
        }
    )
    malon_bgyml = _build_bgyml(
        {
            "Components": {
                "ModelInfoRef": "Work/Component/ModelInfo/Player_Malon_Child.bgyml",
                "ConditionParamRef": "Work/Component/ConditionParam/Player_Child.bgyml",
            }
        }
    )
    rando_bgyml = _build_bgyml(
        {
            "Components": {
                "ModelInfoRef": "Work/Component/ModelInfo/Player_Child.bgyml",
                "ConditionParamRef": "Work/Component/ConditionParam/Player_Child_IceTrap.bgyml",
            }
        }
    )
    merged_raw = _merge_bgyml_three_way(base_bgyml, malon_bgyml, rando_bgyml)
    merged_doc = byml.Byml(merged_raw).parse()
    assert merged_doc["Components"]["ModelInfoRef"] == "Work/Component/ModelInfo/Player_Malon_Child.bgyml"
    assert merged_doc["Components"]["ConditionParamRef"] == "Work/Component/ConditionParam/Player_Child_IceTrap.bgyml"

    base_sarc = _build_sarc({"Actor/Player_Child.bgyml": base_bgyml, "Other.bgyml": base_bgyml})
    malon_sarc = _build_sarc({"Actor/Player_Child.bgyml": malon_bgyml, "Other.bgyml": base_bgyml})
    rando_sarc = _build_sarc({"Actor/Player_Child.bgyml": rando_bgyml, "Other.bgyml": base_bgyml})

    ok, reasons, conflicts = analyze_actor_pack_compatibility(
        base_sarc, [("Playable Malon", malon_sarc), ("Randomizer Seed", rando_sarc)]
    )
    assert ok is True
    assert conflicts == []
    assert any("Actor pack" in r for r in reasons)

    zelda_bgyml = _build_bgyml(
        {
            "Components": {
                "ModelInfoRef": "Work/Component/ModelInfo/Player_Zelda_Child.bgyml",
                "ConditionParamRef": "Work/Component/ConditionParam/Player_Child.bgyml",
            }
        }
    )
    zelda_sarc = _build_sarc({"Actor/Player_Child.bgyml": zelda_bgyml, "Other.bgyml": base_bgyml})
    ok_bad, _, conflicts_bad = analyze_actor_pack_compatibility(
        base_sarc, [("Playable Malon", malon_sarc), ("Playable Zelda", zelda_sarc)]
    )
    assert ok_bad is False
    assert "Actor/Player_Child.bgyml" in conflicts_bad


def test_midna_classify_asset_kind_and_actor_merge_routing():
    assert AppConfig._classify_asset_kind("Pack/Actor/Player_Child.pack.zs") == "Actor Pack (.pack)"
    assert (
        AppConfig._classify_asset_kind(
            "System/Resource/ResourceSizeTable.Product.111.Nin_Ounce_NVN2.rsizetable.zs"
        )
        == "Resource Table (RESTBL)"
    )
    with tempfile.TemporaryDirectory() as td:
        cfg = AppConfig(settings_path=os.path.join(td, "settings.json"))
        mod = StandaloneMod(
            name="CustomActorMod",
            source_path=td,
            origin="staged",
            file_count=1,
            rel_files=["Pack/Actor/Player_Child.pack.zs"],
        )
        assert cfg.mod_merge_kind(mod) == "actor_merge"


def test_midna_resolve_game_binary_skips_launcher_and_picks_direct_game_exe(tmp_path):
    ls_root = tmp_path / "Longshot"
    ver_dir = ls_root / "stable" / "v3.2.0"
    (ver_dir / "romfs").mkdir(parents=True)
    (ver_dir / "mods").mkdir(parents=True)
    (ver_dir / "bin").mkdir(parents=True)
    (ver_dir / "image.bin").write_bytes(b"IMG")

    launcher = ls_root / "LongshotLauncher-v1.0.0-x86_64.appimage"
    launcher.write_bytes(b"APPIMAGE")
    wrapper_bin = ver_dir / "longshot"
    wrapper_bin.write_bytes(b"#!/bin/sh\n")
    wrapper_bin.chmod(wrapper_bin.stat().st_mode | stat.S_IXUSR)

    direct_bin = ver_dir / "bin" / "longshot"
    direct_bin.write_bytes(b"\x7fELF_GAME_BINARY")
    direct_bin.chmod(direct_bin.stat().st_mode | stat.S_IXUSR)

    cfg = AppConfig(settings_path=str(tmp_path / "settings.json"))
    cfg.romfs_dir = str(ver_dir / "romfs")
    cfg.live_mods_dir = str(ver_dir / "mods")
    cfg.longshot_binary = str(launcher)

    resolved = cfg.resolve_game_binary()
    assert resolved == str(direct_bin)
    assert cfg.launch_cwd == str(ver_dir)


def test_overlay_options_dialog_and_hud_canvas_granular_toggles(monkeypatch, tmp_path):
    _ensure_qapp()
    monkeypatch.setattr("oot_rando.gui_qt.state.STATE", tmp_path)
    state = QtAppState()

    assert state.hud_sections_dict() == {k: True for k in QtAppState.HUD_SECTION_KEYS}

    canvas = _HudCanvas()
    sample_model = game_overlay.overlay_model(
        {"Kokiri Sword": 1, "Kokiri Emerald": 1, "Soul (Octorok)": 1, "Hearts": 7},
        {"Kokiri Sword", "Kokiri Emerald", "Soul (Octorok)"},
        {"Kokiri Sword", "Kokiri Emerald", "Soul (Octorok)"},
        [{"id": "c1"}],
        {"c1": {"completed": True}},
        [("Forest Temple", (2, 5), False)],
    )
    sample_model["skulltulas"] = 12
    sample_model["rupees"] = 250
    sample_model["heart_pieces"] = 2
    canvas.set_data(sample_model, 1.0, [])
    full_height = canvas.height()

    dlg = OverlayOptionsDialog(state)
    dlg.minimal_btn.click()
    assert all(v is False for v in state.hud_sections_dict().values())

    canvas.set_sections(state.hud_sections_dict())
    minimal_height = canvas.height()
    assert minimal_height < full_height
    assert len(canvas._visible_cells()) == 3  # 3x9 base inventory remains visible

    dlg.reject()
    assert all(v is True for v in state.hud_sections_dict().values())
