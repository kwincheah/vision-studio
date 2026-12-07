"""Tests for BoT-SORT frame_rate compatibility, ReID filtering, StaffSuppressionCache, BehaviorGate tightening, and 4-fact object_seen_in_hand."""
from __future__ import annotations

import inspect
import os
import sys
from unittest.mock import patch

import cv2
import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if not os.path.isdir(os.path.join(ROOT, "plugins", "theft_recognition_plugin")):
    pytest.skip("External theft_recognition_plugin not installed", allow_module_level=True)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _textured_person(color_top, color_bot):
    img = np.zeros((160, 80, 3), dtype=np.uint8)
    img[8:36, 22:58] = (140, 130, 120)
    img[36:95, 16:64] = color_top
    img[95:152, 20:60] = color_bot
    # Add stripes so std > 6.0 (informative crop)
    img[45:55, 16:64] = (240, 240, 240)
    img[110:120, 20:60] = (30, 30, 30)
    return img


def test_botsort_tool_handles_no_frame_rate_kwarg_in_signature():
    from apex_vision.core.base_tool import ToolStatus
    from apex_vision.core.registry import create_tool_instance
    from apex_vision.sdk import ensure_theft_plugin_loaded
    import ultralytics.trackers.bot_sort as bs_mod

    ensure_theft_plugin_loaded()
    tool = create_tool_instance("BoT-SORT Tracker", "bot_nofps")
    tool.set_param("frame_rate", 8)

    class _FakeBOTSORTNoFrameRate:
        def __init__(self, args):
            self.args = args
            self.encoder = None

        def update(self, dets, img):
            if len(dets) == 0:
                return np.zeros((0, 8), dtype=np.float32)
            x1, y1, x2, y2 = dets.xyxy[0]
            return np.array([[x1, y1, x2, y2, 42.0, 0.9, 0.0, 0.0]], dtype=np.float32)

    assert "frame_rate" not in inspect.signature(_FakeBOTSORTNoFrameRate.__init__).parameters
    frame = np.full((360, 640, 3), 80, dtype=np.uint8)
    dets = [{"Box": [100, 80, 70, 200], "Score": 0.91, "Class": "person", "Class_Id": 0, "Keypoints": []}]
    with patch.object(bs_mod, "BOTSORT", _FakeBOTSORTNoFrameRate):
        res = tool.execute({"Image": frame, "Detections": dets})
    assert res.status == ToolStatus.OK
    assert res.outputs["Tracked_Count"] == 1
    assert res.outputs["Tracks"][0]["track_id"] == 42


def test_reid_embedder_pickup_filtering_and_staff_suppression():
    from apex_vision.sdk.runtime import get_theft_submodule

    reid_mod = get_theft_submodule("reid_embedder")
    beh_mod = get_theft_submodule("behavior_core")

    emb_engine = reid_mod.get_shared_reid_embedder()
    red_blue = _textured_person((20, 20, 220), (180, 40, 20))
    red_blue_2 = _textured_person((25, 25, 210), (175, 45, 25))
    green_black = _textured_person((20, 210, 20), (20, 20, 20))

    e1 = emb_engine.extract_embedding(red_blue)
    e1b = emb_engine.extract_embedding(red_blue_2)
    e2 = emb_engine.extract_embedding(green_black)
    assert e1 is not None and e1b is not None and e2 is not None
    assert reid_mod.cosine_similarity(e1, e1b) > 0.85
    assert reid_mod.cosine_similarity(e1, e2) < 0.65

    pool = beh_mod.RecentPickupsPool(ttl_sec=120.0)
    pool.record_pickup(camera_id="cam_24", track_id=1, ts=10.0, person_crop_bgr=red_blue, shelf_zone="Snacks")

    # Mismatched stranger (green shirt) is filtered out when min_reid_sim=0.68
    sheet_miss, meta_miss = pool.build_reference_sheet(
        20.0, query_embedding=e2, query_informative=True, min_reid_sim=0.68
    )
    assert sheet_miss is None and meta_miss == []

    # Matching shopper (red shirt) is retained
    sheet_hit, meta_hit = pool.build_reference_sheet(
        20.0, query_embedding=e1b, query_informative=True, min_reid_sim=0.68
    )
    assert sheet_hit is not None and len(meta_hit) == 1

    # StaffSuppressionCache
    sc = reid_mod.StaffSuppressionCache(ttl_sec=600.0)
    sc.record_staff("cam_01", e2, ts=100.0, reason="staff_stocking")
    assert sc.is_suppressed("cam_01", e2, now_ts=120.0) is True
    assert sc.is_suppressed("cam_01", e1, now_ts=120.0) is False


def test_behavior_gate_strict_no_shelf_and_tiny_track_and_four_fact():
    from apex_vision.sdk.runtime import get_theft_submodule

    beh_mod = get_theft_submodule("behavior_core")
    vlm_mod = get_theft_submodule("vlm_core")

    gate = beh_mod.BehaviorGate("cam_01", "Counter", dwell_sec=0.5, release_wait_sec=0.4, cooldown_sec=12.0, strict_path_b=True)
    frame = np.full((360, 640, 3), 80, dtype=np.uint8)
    frame[90:290, 170:230] = (30, 60, 200)

    # 1. Tiny background track (<14% of 360px = 50px) is ignored
    tiny_kps = [[200.0, 100.0, 0.9] for _ in range(17)]
    gate.step(frame, 1.0, [{"track_id": 99, "bbox": [180, 90, 25, 40], "keypoints": tiny_kps}], [])
    assert 99 not in gate._tracks

    # 2. Strict Path B on no-shelf camera blocks garment_hide without a ReID-matched pickup
    def mk_kps(lw, rw, sh_span=50.0):
        pts = [[0.0, 0.0, 0.0] for _ in range(17)]
        pts[0] = [200.0, 95.0, 0.9]
        pts[5] = [200.0 - sh_span / 2.0, 130.0, 0.9]
        pts[6] = [200.0 + sh_span / 2.0, 130.0, 0.9]
        pts[11] = [182.0, 210.0, 0.9]
        pts[12] = [218.0, 210.0, 0.9]
        pts[9] = [float(lw[0]), float(lw[1]), 0.92]
        pts[10] = [float(rw[0]), float(rw[1]), 0.92]
        return pts

    open_kps = mk_kps((130, 170), (270, 170), sh_span=52.0)
    tuck_bladed_kps = mk_kps((196, 175), (204, 175), sh_span=16.0)
    for i in range(4):
        gate.step(frame, 1.0 + i * 0.3, [{"track_id": 5, "bbox": [160, 80, 80, 220], "keypoints": open_kps}], [])
    for i in range(4, 14):
        _, c, _ = gate.step(frame, 1.0 + i * 0.3, [{"track_id": 5, "bbox": [160, 80, 80, 220], "keypoints": tuck_bladed_kps}], [])
        assert c is None

    # 3. 4-fact gate suppresses non-merchandise, empty, or vague object_seen_in_hand
    for bad_obj in ("none", "", "not visible", "obscured", "unidentified", "shopping basket"):
        dec, _, _, reasons, _ = vlm_mod.evaluate_four_fact_verdict(
            {
                "behavior_category": "high_risk_concealment_attempt",
                "confidence_score": 0.92,
                "item_removed_from_shelf": "yes",
                "visible_destination": "personal_bag_or_clothing",
                "likely_personal_object": False,
                "staff_or_byob_indicator": False,
                "object_seen_in_hand": bad_obj,
            },
            65.0,
        )
        assert dec == "SUPPRESSED_BY_4FACT", f"Expected suppression for {bad_obj!r}"
        assert any("no_merchandise_object_seen" in r for r in reasons)

    # Concrete packaged merchandise with "bag" or "bottle" in name must NOT be suppressed
    for good_obj in ("bag of chips", "bottled drink"):
        dec_ok, _, _, _, _ = vlm_mod.evaluate_four_fact_verdict(
            {
                "behavior_category": "high_risk_concealment_attempt",
                "confidence_score": 0.92,
                "item_removed_from_shelf": "yes",
                "visible_destination": "personal_bag_or_clothing",
                "likely_personal_object": False,
                "staff_or_byob_indicator": False,
                "object_seen_in_hand": good_obj,
            },
            65.0,
        )
        assert dec_ok == "ALERT", f"Expected ALERT for {good_obj!r}"


def test_blind_stage2_prompt_and_subject_video_crop():
    from apex_vision.sdk.runtime import get_theft_submodule

    beh_mod = get_theft_submodule("behavior_core")
    vlm_mod = get_theft_submodule("vlm_core")

    sys_p, usr_p = vlm_mod.build_vlm_prompts({
        "camera_id": "cam_01",
        "camera_name": "Aisle 1",
        "zone_names": ["Snacks"],
        "trigger_mode": "shelf_free_tuck",
        "shelf_delta_status": "confirmed",
        "shelf_delta_score": 0.85,
        "context_vessels": ["backpack", "handbag"],
        "dwell_sec": 18.4,
        "video_crop_norm": [0.25, 0.20, 0.40, 0.60],
        "_using_native_video": True,
    })
    assert "hand_target_area" in sys_p
    assert usr_p == vlm_mod.USER_PROMPT
    assert "Review this ~10-second CCTV clip for shoplifting or concealment." in usr_p
    for leaked in (
        "Trigger Path:",
        "shelf_free_tuck",
        "Localized Shelf Delta:",
        "confirmed (score=",
        "Nearby Detected Objects:",
        "backpack",
        "Subject Dwell",
        "18.4s",
        "Aisle 1",
        "Snacks",
    ):
        assert leaked not in usr_p

    # Subject-centered crop on 1920x1080 frame produces normalized box with context padding
    crop = beh_mod.compute_subject_video_crop_norm(
        [[860, 320, 120, 320], [880, 330, 125, 325]],
        [880, 330, 125, 325],
        1920,
        1080,
    )
    assert crop is not None and len(crop) == 4
    nx, ny, nw, nh = crop
    assert 0.0 <= nx < 0.45 and 0.0 <= ny < 0.30
    assert 0.35 <= nw < 0.90 and 0.40 <= nh <= 1.0

    # Full-frame subject skips cropping (returns None)
    assert beh_mod.compute_subject_video_crop_norm([[10, 10, 1880, 1050]], None, 1920, 1080) is None

    # encode_ring_clip_mp4_bytes applies crop_norm and scales cropped region to max_dim
    frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
    frame[:, :] = (20, 20, 20)
    frame[200:950, 600:1300] = (40, 180, 90)
    ok, buf = cv2.imencode(".jpg", frame)
    assert ok
    ring = [(1.0 + i * 0.125, buf.tobytes()) for i in range(4)]
    mp4 = vlm_mod.encode_ring_clip_mp4_bytes(ring, default_fps=8.0, max_dim=768, crop_norm=[0.3125, 0.1852, 0.3646, 0.6944])
    assert mp4 is not None and len(mp4) > 100

    import tempfile
    from pathlib import Path

    with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tf:
        tf.write(mp4)
        tmp_mp4 = Path(tf.name)
    try:
        cap = cv2.VideoCapture(str(tmp_mp4))
        ok_r, dec_f = cap.read()
        cap.release()
        assert ok_r and dec_f is not None
        assert dec_f.shape[:2] == (750, 700)
        # Cropped region is green (40, 180, 90), not outer dark gray (20, 20, 20)
        mean_g = float(dec_f[:, :, 1].mean())
        assert mean_g > 120.0
    finally:
        tmp_mp4.unlink(missing_ok=True)

    mp4_512 = vlm_mod.encode_ring_clip_mp4_bytes(ring, default_fps=8.0, max_dim=512, crop_norm=[0.3125, 0.1852, 0.3646, 0.6944])
    assert mp4_512 is not None and len(mp4_512) > 100
    with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tf2:
        tf2.write(mp4_512)
        tmp_mp4_512 = Path(tf2.name)
    try:
        cap2 = cv2.VideoCapture(str(tmp_mp4_512))
        ok_r2, dec_f2 = cap2.read()
        cap2.release()
        assert ok_r2 and dec_f2 is not None
        assert max(dec_f2.shape[:2]) == 512
    finally:
        tmp_mp4_512.unlink(missing_ok=True)


def test_directml_lock_disables_dynamic_batch_and_detached_worker_stop():
    import threading
    from unittest.mock import MagicMock, patch
    from apex_vision.core.dl_engine import get_dml_exec_lock
    from apex_vision.sdk.runtime import ApexRuntimeEngine, get_theft_submodule

    lock1 = get_dml_exec_lock()
    lock2 = get_dml_exec_lock()
    assert lock1 is lock2
    assert isinstance(lock1, type(threading.Lock()))

    pose_mod = get_theft_submodule("pose_detector_tool")
    bag_mod = get_theft_submodule("context_detector_tool")

    fake_inp = MagicMock()
    fake_inp.name = "images"
    fake_inp.shape = ["batch", 3, 640, 640]
    fake_sess = MagicMock()
    fake_sess.get_inputs.return_value = [fake_inp]
    fake_sess.get_providers.return_value = ["DmlExecutionProvider", "CPUExecutionProvider"]
    fake_sess.get_modelmeta.return_value = MagicMock(custom_metadata_map={})

    with patch("onnxruntime.InferenceSession", return_value=fake_sess):
        ps = pose_mod._OnnxPoseSession("dummy_pose.onnx", ["DmlExecutionProvider", "CPUExecutionProvider"])
        bs = bag_mod._OnnxBagSession("dummy_bag.onnx", ["DmlExecutionProvider", "CPUExecutionProvider"])
        assert ps._using_dml is True
        assert bs._using_dml is True
        assert ps.supports_dynamic_batch is False
        assert bs.supports_dynamic_batch is False
        assert ps.broker._max_batch == 1
        assert bs.broker._max_batch == 1

    # _stop_workers_detached signals _stop_evt on all workers before joining
    calls = []
    w1 = MagicMock()
    w1._stop_evt = threading.Event()
    w1.stop.side_effect = lambda timeout_sec=2.0: calls.append(("w1", w1._stop_evt.is_set(), timeout_sec))
    w2 = MagicMock()
    w2._stop_evt = threading.Event()
    w2.stop.side_effect = lambda timeout_sec=2.0: calls.append(("w2", w2._stop_evt.is_set(), timeout_sec))
    ApexRuntimeEngine._stop_workers_detached([w1, w2])
    assert calls == [("w1", True, 2.0), ("w2", True, 2.0)]
