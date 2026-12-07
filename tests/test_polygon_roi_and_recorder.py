"""Tests for multi-point polygon ROIs across BehaviorGate, ShelfDelta, MotionGate, and ROIZoneManagerTool."""
from __future__ import annotations

import os
import sys

import cv2
import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if not os.path.isdir(os.path.join(ROOT, "plugins", "theft_recognition_plugin")):
    pytest.skip("External theft_recognition_plugin not installed", allow_module_level=True)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def test_polygon_shelf_rejects_walkway_wrist_inside_bounding_box():
    from apex_vision.sdk.runtime import get_theft_submodule

    beh_mod = get_theft_submodule("behavior_core")
    sd_mod = get_theft_submodule("shelf_delta")

    # Diagonal triangle shelf in top-left corner: (0,0), (0.5,0), (0,0.8)
    # Its bounding box is [0..0.5, 0..0.8] (320x288 on 640x360),
    # so point (260, 220) -> norm (0.406, 0.611) is INSIDE bounding box but OUTSIDE the triangle!
    poly_zone = {
        "name": "diag_shelf",
        "role": "shelf",
        "points_norm": [[0.0, 0.0], [0.5, 0.0], [0.0, 0.8]],
        "rect_norm": [0.0, 0.0, 0.5, 0.8],
    }
    aisle_zone = {
        "name": "aisle_1",
        "role": "aisle",
        "points_norm": [[0.2, 0.2], [0.9, 0.2], [0.9, 0.95], [0.2, 0.95]],
        "rect_norm": [0.2, 0.2, 0.7, 0.75],
    }

    gate = beh_mod.BehaviorGate("cam_poly", "DiagShelf", dwell_sec=0.5, release_wait_sec=1.0, cooldown_sec=12.0, zones=[poly_zone, aisle_zone])
    frame = np.full((360, 640, 3), 70, dtype=np.uint8)

    def mk_kps(lw, rw):
        pts = [[0.0, 0.0, 0.0] for _ in range(17)]
        pts[0] = [260.0, 120.0, 0.9]
        pts[5] = [235.0, 150.0, 0.9]
        pts[6] = [285.0, 150.0, 0.9]
        pts[11] = [242.0, 225.0, 0.9]
        pts[12] = [278.0, 225.0, 0.9]
        pts[9] = [float(lw[0]), float(lw[1]), 0.92]
        pts[10] = [float(rw[0]), float(rw[1]), 0.92]
        return pts

    # Wrist at (260, 220): inside bounding box [0..320, 0..288], OUTSIDE diagonal polygon!
    for i in range(4):
        gate.step(frame, i * 0.3, [{"track_id": 1, "bbox": [220, 110, 80, 180], "keypoints": mk_kps((260, 220), (300, 190))}], [])
    assert gate._tracks[1]["reach_ts"] is None

    # Wrist at (40, 40): strictly INSIDE diagonal polygon -> triggers reach_ts!
    gate.step(frame, 1.5, [{"track_id": 1, "bbox": [220, 110, 80, 180], "keypoints": mk_kps((40, 40), (300, 190))}], [])
    assert gate._tracks[1]["reach_ts"] == 1.5

    # ShelfDelta ignores changes in bounding box outside the polygon
    sd = sd_mod.LocalizedShelfDeltaTracker()
    shelf_rect = [(0, 0, 320, 288)]
    shelf_poly = [np.array([[0, 0], [320, 0], [0, 288]], dtype=np.int32)]
    for ts in (0.0, 0.25, 0.5, 0.75):
        sd.step(frame, ts, shelf_rect, [], shelf_polys=shelf_poly)
    # Draw bright change in bottom-right corner of bounding box (outside polygon!)
    changed = frame.copy()
    cv2.rectangle(changed, (240, 200), (310, 270), (255, 255, 255), -1)
    sd.step(changed, 1.0, shelf_rect, [{"tid": 2, "bbox": (210, 150, 70, 140), "wrists": [(255, 215)], "reach_active": True, "touched_shelf_idx": 0}], shelf_polys=shelf_poly)
    res = sd.step(changed, 1.4, shelf_rect, [{"tid": 2, "bbox": (400, 150, 70, 140), "wrists": [(420, 200)], "reach_active": False, "touched_shelf_idx": None}], shelf_polys=shelf_poly)
    assert res[2]["confirmed"] is False


def test_roi_zone_manager_and_motion_gate_support_polygons():
    from apex_vision.core.base_tool import ToolStatus
    from apex_vision.core.registry import create_tool_instance
    from apex_vision.sdk import ensure_theft_plugin_loaded

    ensure_theft_plugin_loaded()
    roi_mgr = create_tool_instance("ROI Zone Manager", "roi_poly")
    roi_mgr.set_param("zones", [
        {"name": "aisle_diag", "role": "aisle", "points_norm": [[0.5, 0.0], [1.0, 0.0], [1.0, 1.0]]},
    ])
    frame = np.zeros((180, 320, 3), dtype=np.uint8)
    r_roi = roi_mgr.execute({"Image": frame})
    assert r_roi.status == ToolStatus.OK
    nz = r_roi.outputs["Normalized_Zones"]
    assert len(nz) == 1 and len(nz[0]["points_norm"]) == 3

    mg = create_tool_instance("Motion Gate", "mg_poly")
    mg.set_param("tail_sec", 0.5)
    assert mg.execute({"Image": frame, "Timestamp": 0.0, "Zones": nz}).outputs["Active"] is True
    # Change in bottom-left of bounding box [0.5..1.0, 0.0..1.0], which is OUTSIDE the upper-right triangle!
    moved_outside = frame.copy()
    moved_outside[140:175, 165:195] = 255
    assert mg.execute({"Image": moved_outside, "Timestamp": 1.0, "Zones": nz}).outputs["Active"] is False
    # Change inside upper-right triangle -> wakes Motion Gate
    moved_inside = moved_outside.copy()
    moved_inside[20:70, 260:310] = 255
    assert mg.execute({"Image": moved_inside, "Timestamp": 1.5, "Zones": nz}).outputs["Active"] is True
