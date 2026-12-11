"""Tests for uncropped high-res uniform-4FPS video, episode slicing, worker veto, and DG guards."""
from __future__ import annotations

from types import SimpleNamespace
import time

import cv2
import numpy as np

from apex_vision.core.decision_engine import (
    DecisionConfig,
    evaluate_decision_escalation,
    normalize_decision_resolution,
)
from apex_vision.sdk.runtime import DecisionGateDispatcher, get_theft_submodule
from apex_vision.sdk.stream_worker import CameraStreamWorker

_vlm_core = get_theft_submodule("vlm_core")
encode_ring_clip_mp4_bytes = _vlm_core.encode_ring_clip_mp4_bytes
resample_ring_frames_uniform = _vlm_core.resample_ring_frames_uniform
slice_episode_ring_frames = _vlm_core.slice_episode_ring_frames


def _make_jpg(w: int = 640, h: int = 480) -> bytes:
    img = np.zeros((h, w, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return buf.tobytes()


def test_decision_resolution_supports_high_and_defaults_high():
    assert normalize_decision_resolution("high") == "high"
    assert normalize_decision_resolution("medium") == "medium"
    assert normalize_decision_resolution("low") == "low"
    assert normalize_decision_resolution("") == "high"
    assert DecisionConfig().resolution == "high"
    assert DecisionConfig().score_threshold == 1.85


def test_worker_restocking_veto_blocks_escalation():
    cfg = DecisionConfig(noul_threshold=0.50, score_threshold=1.85)
    qs = cfg.build_questions()
    assert "worker_restocking" in qs

    # When concealment < 0.50 and worker_restocking >= 0.75, it vetoes
    esc, reason, *_ = evaluate_decision_escalation(
        {
            "worker_restocking": {"type": "noul", "noul": 0.82, "confidence": 0.82},
            "concealment_attempt": {"type": "noul", "noul": 0.30, "confidence": 0.70},
            "suspicion_level": {"type": "score", "score": 2.10, "confidence": 0.90},
        },
        cfg,
    )
    assert esc is False
    assert reason.startswith("worker_restocking")

    # Genuine concealment >= 0.50 is NOT overridden by a borderline worker score
    esc_real, *_ = evaluate_decision_escalation(
        {
            "worker_restocking": {"type": "noul", "noul": 0.76, "confidence": 0.76},
            "concealment_attempt": {"type": "noul", "noul": 0.65, "confidence": 0.65},
            "suspicion_level": {"type": "score", "score": 2.00, "confidence": 0.80},
        },
        cfg,
    )
    assert esc_real is True

    # worker_restocking < 0.75 must not veto or trigger on its own
    esc2, reason2, *_ = evaluate_decision_escalation(
        {
            "worker_restocking": {"type": "noul", "noul": 0.65, "confidence": 0.65},
            "concealment_attempt": {"type": "noul", "noul": 0.15, "confidence": 0.85},
            "suspicion_level": {"type": "score", "score": 0.50, "confidence": 0.85},
        },
        cfg,
    )
    assert esc2 is False
    assert "worker_restocking" not in reason2


def test_staff_suppression_clear_camera():
    from apex_vision.sdk.runtime import get_theft_submodule
    reid_mod = get_theft_submodule("reid_embedder")
    cache = reid_mod.StaffSuppressionCache(ttl_sec=600.0)
    emb_06 = np.zeros(16, dtype=np.float32)
    emb_06[:8] = 1.0
    emb_06 /= np.linalg.norm(emb_06)
    emb_08 = np.zeros(16, dtype=np.float32)
    emb_08[8:] = 1.0
    emb_08 /= np.linalg.norm(emb_08)
    now = time.monotonic()
    cache.record_staff("cam_06", emb_06, now)
    cache.record_staff("cam_08", emb_08, now)
    assert cache.is_suppressed("cam_06", emb_06, now + 1.0) is True
    cache.clear_camera("cam_06")
    assert cache.is_suppressed("cam_06", emb_06, now + 1.0) is False
    assert cache.is_suppressed("cam_08", emb_08, now + 1.0) is True


def test_resample_uniform_4fps_and_uncropped_highres():
    jpg = _make_jpg(640, 480)
    # 5s @ 2 FPS + 5s @ 8 FPS = 10s span, 50 variable-rate frames
    ring = [(i * 0.5, jpg) for i in range(10)] + [(5.0 + i * 0.125, jpg) for i in range(41)]
    uniform = resample_ring_frames_uniform(ring, target_fps=4.0)
    assert len(uniform) == 41  # 10s * 4 FPS + 1
    dts = [uniform[i + 1][0] - uniform[i][0] for i in range(len(uniform) - 1)]
    assert all(abs(dt - 0.25) < 1e-6 for dt in dts)

    mp4 = encode_ring_clip_mp4_bytes(ring, default_fps=4.0, max_dim=0, crop_norm=(0.2, 0.2, 0.3, 0.3))
    assert mp4 and len(mp4) > 0


def test_slice_episode_ring_frames_clamps_6_to_15s():
    jpg = _make_jpg(64, 48)
    ring = [(float(t) * 0.5, jpg) for t in range(41)]  # 0.0s .. 20.0s
    # Episode 9.0 -> 14.0 => padded 7.0 -> 16.0 (9s)
    sliced = slice_episode_ring_frames(ring, episode_start_ts=9.0, trigger_ts=14.0)
    assert 6.5 <= sliced[0][0] <= 7.1
    assert 15.9 <= sliced[-1][0] <= 16.5

    # Very short episode (12.0 -> 12.5) => clamped up to at least 6s
    short_s = slice_episode_ring_frames(ring, episode_start_ts=12.0, trigger_ts=12.5)
    assert (short_s[-1][0] - short_s[0][0]) >= 5.5

    # Very long episode (1.0 -> 18.0) => clamped down to <= 15s
    long_s = slice_episode_ring_frames(ring, episode_start_ts=1.0, trigger_ts=18.0)
    assert (long_s[-1][0] - long_s[0][0]) <= 15.5


def test_stream_worker_time_based_ring_pruning():
    cam = SimpleNamespace(camera_id="cam_test", name="Test", rtsp_url="", enabled=False, zones=[])
    w = CameraStreamWorker(cam, ring_buffer_sec=10.0, ring_fps=8.0, ring_max_width=0)
    assert w._ring_max_width == 0
    assert w._ring_buffer_sec == 10.0
    # Simulate 2 FPS idle frames spanning 30s — time pruning should keep only ~10s
    for i in range(60):
        ts = float(i) * 0.5
        w._ring.append((ts, b"jpg"))
        while len(w._ring) > 2 and (ts - float(w._ring[0][0])) > w._ring_buffer_sec:
            w._ring.popleft()
    snap = w.snapshot_ring_buffer()
    assert (snap[-1][0] - snap[0][0]) <= 10.0 + 1e-6


def test_decision_gate_per_camera_cooldown_and_daily_budget():
    calls = []

    class DummyVlm:
        queue_depth = 0
        def submit(self, *a, **kw):
            pass

    cfg = DecisionConfig(enabled=True, provider="google", model_name="gemini-decision-1", api_key="test-key")
    disp = DecisionGateDispatcher(
        cfg,
        vlm_worker=DummyVlm(),
        encode_mp4_fn=lambda *a, **kw: b"fake-mp4",
        audit_logger=SimpleNamespace(),
        per_cam_cooldown_sec=30.0,
        daily_budget=2,
        post_roll_sec=0.0,
    )
    disp._worker.submit = lambda payload, mp4, cfg_override=None: calls.append(payload[0]["camera_id"])  # type: ignore[method-assign]
    try:
        jpg = _make_jpg(64, 48)
        ring = [(0.0, jpg), (1.0, jpg)]
        grid = np.zeros((32, 32, 3), dtype=np.uint8)

        # cam_01 accepted, second cam_01 within 30s dropped
        disp.submit({"camera_id": "cam_01", "track_id": 1}, grid, ring)
        disp.submit({"camera_id": "cam_01", "track_id": 2}, grid, ring)
        # cam_02 accepted (daily_count = 2)
        disp.submit({"camera_id": "cam_02", "track_id": 3}, grid, ring)
        # cam_03 dropped because daily_budget=2 reached
        disp.submit({"camera_id": "cam_03", "track_id": 4}, grid, ring)

        assert calls == ["cam_01", "cam_02"]
    finally:
        disp.stop()


def test_apex_solution_includes_decision_gate_and_upgrades_legacy_v2(tmp_path):
    from apex_vision.sdk.runtime import ApexSolution

    cam = SimpleNamespace(camera_id="cam_01", name="Aisle 1", rtsp_url="rtsp://127.0.0.1/c1", enabled=True, zones=[])
    vlm_cfg = SimpleNamespace(
        provider="gemini",
        base_url="",
        model_name="gemini-3.5-flash-lite",
        api_key="SECRET_KEY_ABC",
        timeout_sec=60.0,
        alert_threshold_pct=65.0,
        use_native_video=True,
        video_fps=2.0,
        max_sequence_frames=14,
        media_resolution="high",
        thinking_level="low",
        disable_reasoning=False,
        decision_gate=SimpleNamespace(
            enabled=True,
            provider="google",
            model_name="gemini-decision-1",
            api_key="SECRET_DG_KEY",
            resolution="high",
            noul_threshold=0.50,
            score_threshold=1.85,
            fail_open=False,
            timeout_sec=30.0,
        ),
    )
    sol = ApexSolution.build_from_cameras([cam], vlm_cfg=vlm_cfg)
    assert sol.schema_version == 3
    proc = sol["cam_01"]
    nd_dec = proc.node("node_decision")
    assert nd_dec is not None
    assert nd_dec.parameters["resolution"] == "high"
    assert nd_dec.parameters["score_threshold"] == 1.85
    conns = {(c.from_node, c.from_port, c.to_node, c.to_port) for c in proc.pipeline.connections}
    assert ("node_behavior", "Triggered", "node_decision", "Triggered") in conns
    assert ("node_behavior", "Grid_Image", "node_decision", "Image") in conns
    assert ("node_decision", "Passed", "node_vlm", "Triggered") in conns

    out_xml = tmp_path / "sol.apex"
    sol.save(out_xml)
    xml_txt = out_xml.read_text(encoding="utf-8")
    assert "SECRET_KEY_ABC" not in xml_txt
    assert "SECRET_DG_KEY" not in xml_txt
    assert "08_Decision_Gate" in xml_txt

    # Simulate legacy v2 flow without node_decision
    pipe = proc.pipeline
    pipe.remove_node("node_decision")
    pipe.connect("node_behavior", "Triggered", "node_vlm", "Triggered")
    sol.manager.global_variables["schema_version"] = 2
    assert sol.upgrade_schema_if_needed() is True
    assert sol.schema_version == 3
    assert "node_decision" in pipe.nodes
    conns_up = {(c.from_node, c.from_port, c.to_node, c.to_port) for c in pipe.connections}
    assert ("node_decision", "Passed", "node_vlm", "Triggered") in conns_up
    assert ("node_behavior", "Triggered", "node_vlm", "Triggered") not in conns_up


def test_postroll_monotonicity_guard_and_local_file_bypass():
    submitted_rings = []

    class DummyVlm:
        queue_depth = 0
        def submit(self, *a, **kw):
            pass

    cfg = DecisionConfig(enabled=True, provider="google", model_name="gemini-decision-1", api_key="test-key")
    jpg = _make_jpg(64, 48)
    orig_ring = [(float(i), jpg) for i in range(10)]  # 0..9s
    rewound_ring = [(0.0, jpg), (1.0, jpg), (1.8, jpg)]  # EOF rewound!

    disp = DecisionGateDispatcher(
        cfg,
        vlm_worker=DummyVlm(),
        encode_mp4_fn=lambda *a, **kw: b"fake-mp4",
        audit_logger=SimpleNamespace(),
        get_ring_fn=lambda _cid: (lambda: list(rewound_ring)),
        is_local_file_fn=lambda cid: cid == "cam_local",
        per_cam_cooldown_sec=30.0,
        daily_budget=100,
        post_roll_sec=0.05,
    )
    disp._worker.submit = lambda payload, mp4, cfg_override=None: submitted_rings.append((payload[0]["camera_id"], list(payload[2])))  # type: ignore[method-assign]
    try:
        grid = np.zeros((32, 32, 3), dtype=np.uint8)
        # 1) Live stream where fresh ring rewound -> _finalize_and_dispatch must keep orig_ring (end=9.0)
        disp._finalize_and_dispatch({"camera_id": "cam_live", "track_id": 1}, grid, orig_ring, None, lambda: list(rewound_ring))
        assert len(submitted_rings) == 1
        assert submitted_rings[0][1][-1][0] == 9.0

        # 2) Local file skips 30s cooldown & skips post-roll
        disp.submit({"camera_id": "cam_local", "track_id": 1}, grid, orig_ring)
        disp.submit({"camera_id": "cam_local", "track_id": 2}, grid, orig_ring)
        assert len(submitted_rings) == 3
        assert submitted_rings[1][1][-1][0] == 9.0
    finally:
        disp.stop()


def test_slice_episode_ring_frames_handles_out_of_domain_timestamps():
    jpg = _make_jpg(64, 48)
    ring = [(float(t), jpg) for t in range(12)]  # 0..11s (local file PTS)
    # Out-of-domain trigger_ts (e.g., 5000.0s monotonic) should fall back cleanly instead of empty slice
    sliced = slice_episode_ring_frames(ring, episode_start_ts=4995.0, trigger_ts=5000.0)
    assert len(sliced) == len(ring)


