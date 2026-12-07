"""Media evidence helpers (2x3 grids, MP4 ring clips, disk retention, VLM JSONL audit logger) for Apex Vision SDK."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import tempfile
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np


def save_grid_jpeg(grid_bgr: np.ndarray, out_path: str | Path, quality: int = 88) -> str:
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.stem + ".tmp" + p.suffix)
    ok, buf = cv2.imencode(".jpg", grid_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        raise RuntimeError(f"Failed to encode grid JPEG for {p}")
    with tmp.open("wb") as fh:
        fh.write(buf.tobytes())
    os.replace(tmp, p)
    return str(p)


def resample_ring_frames_uniform(
    ring_frames: List[Tuple[float, bytes]],
    target_fps: float = 4.0,
) -> List[Tuple[float, bytes]]:
    """Resample variable-rate (ts, jpg) pairs onto a uniform time grid at `target_fps`."""
    valid: List[Tuple[float, bytes]] = [
        (float(ts), bytes(jpg))
        for ts, jpg in (ring_frames or ())
        if jpg
    ]
    if len(valid) < 2:
        return valid
    valid.sort(key=lambda item: item[0])
    t0 = valid[0][0]
    t_end = valid[-1][0]
    span = t_end - t0
    if span <= 0.05:
        return valid

    fps = max(1.0, min(30.0, float(target_fps or 4.0)))
    step = 1.0 / fps
    n_steps = max(2, int(round(span * fps)) + 1)
    if n_steps > 180:
        n_steps = 180
        step = span / float(n_steps - 1)

    out: List[Tuple[float, bytes]] = []
    idx = 0
    n_src = len(valid)
    for i in range(n_steps):
        target_t = t_end if i == n_steps - 1 else (t0 + i * step)
        while idx + 1 < n_src and abs(valid[idx + 1][0] - target_t) <= abs(valid[idx][0] - target_t):
            idx += 1
        out.append((target_t, valid[idx][1]))
    return out


def write_ring_clip_mp4(
    ring_frames: List[Tuple[float, bytes]],
    out_path: str | Path,
    default_fps: float = 4.0,
) -> Optional[str]:
    """Decode JPEG ring buffer frames into a uniform-FPS MP4 file atomically."""
    if not ring_frames:
        return None
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)

    fps = max(1.0, min(30.0, float(default_fps or 4.0)))
    uniform_frames = resample_ring_frames_uniform(ring_frames, target_fps=fps) if len(ring_frames) >= 2 else ring_frames

    decoded: List[np.ndarray] = []
    for _, jpg in uniform_frames:
        if not jpg:
            continue
        frame = cv2.imdecode(np.frombuffer(jpg, dtype=np.uint8), cv2.IMREAD_COLOR)
        if frame is not None and frame.size > 0:
            decoded.append(frame)

    if not decoded:
        return None

    h, w = decoded[0].shape[:2]

    tmp = p.with_name(p.stem + ".tmp" + p.suffix)
    writer = cv2.VideoWriter(str(tmp), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    if not writer.isOpened():
        return None
    try:
        for frame in decoded:
            if frame.shape[0] != h or frame.shape[1] != w:
                frame = cv2.resize(frame, (w, h))
            writer.write(frame)
    finally:
        writer.release()

    if not tmp.is_file() or tmp.stat().st_size == 0:
        return None
    os.replace(tmp, p)
    return str(p)


def encode_ring_clip_mp4_bytes(
    ring_frames: List[Tuple[float, bytes]],
    default_fps: float = 4.0,
    max_dim: int = 0,
    max_bytes: int = 18 * 1024 * 1024,
) -> Optional[bytes]:
    """Encode ring-buffer JPEG frames into uniform-FPS uncropped MP4 bytes."""
    if not ring_frames or len(ring_frames) < 2:
        return None

    fps = max(1.0, min(30.0, float(default_fps or 4.0)))
    uniform_frames = resample_ring_frames_uniform(ring_frames, target_fps=fps)
    if len(uniform_frames) < 2:
        return None

    decoded: List[np.ndarray] = []
    for _, jpg in uniform_frames:
        frame = cv2.imdecode(np.frombuffer(jpg, dtype=np.uint8), cv2.IMREAD_COLOR)
        if frame is not None and frame.size > 0:
            decoded.append(frame)

    if len(decoded) < 2:
        return None

    def _encode_at(dim_cap: int) -> Optional[bytes]:
        src_h, src_w = decoded[0].shape[:2]
        scale = min(1.0, float(dim_cap) / float(max(1, src_w, src_h))) if dim_cap > 0 else 1.0
        out_w = max(16, int(round(src_w * scale)) & ~1)
        out_h = max(16, int(round(src_h * scale)) & ~1)

        tmp_path: Optional[str] = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tf:
                tmp_path = tf.name
            writer = cv2.VideoWriter(tmp_path, cv2.VideoWriter_fourcc(*"mp4v"), fps, (out_w, out_h))
            if not writer.isOpened():
                return None
            try:
                for fr in decoded:
                    if fr.shape[1] != out_w or fr.shape[0] != out_h:
                        fr = cv2.resize(fr, (out_w, out_h), interpolation=cv2.INTER_LINEAR)
                    writer.write(fr)
            finally:
                writer.release()
            data = Path(tmp_path).read_bytes()
            return data if len(data) > 0 else None
        finally:
            if tmp_path:
                try:
                    Path(tmp_path).unlink(missing_ok=True)
                except OSError:
                    pass

    cap_px = 0 if int(max_dim or 0) <= 0 else max(240, int(max_dim))
    data = _encode_at(cap_px)
    if data and len(data) <= max_bytes:
        return data
    for fallback_dim in (1280, 768, 480):
        if cap_px == 0 or cap_px > fallback_dim:
            data_small = _encode_at(fallback_dim)
            if data_small and len(data_small) <= max_bytes:
                return data_small
    return None


class RetentionManager:
    """Periodic cleanup enforcing retention_days, max_evidence_gb, and log retention limits."""

    _ACTIVE_LOG_FILES = {"ai_engine.log", "desktop_app.log", "vlm_calls.jsonl"}

    def __init__(
        self,
        evidence_dir: str | Path,
        retention_days: int = 30,
        max_evidence_gb: float = 20.0,
        *,
        logs_dir: Optional[str | Path] = None,
        log_retention_days: int = 7,
        max_logs_mb: float = 100.0,
    ):
        self.evidence_dir = Path(evidence_dir)
        self.retention_days = max(1, int(retention_days))
        self.max_evidence_gb = max(0.01, float(max_evidence_gb))
        self.logs_dir = Path(logs_dir) if logs_dir is not None else None
        self.log_retention_days = max(1, min(self.retention_days, int(log_retention_days)))
        self.max_logs_mb = max(5.0, float(max_logs_mb))
        self._lock = threading.Lock()
        self._stop_evt = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def update_limits(self, retention_days: int, max_evidence_gb: float) -> None:
        with self._lock:
            self.retention_days = max(1, int(retention_days))
            self.max_evidence_gb = max(0.01, float(max_evidence_gb))
            self.log_retention_days = max(1, min(self.retention_days, self.log_retention_days))

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_evt.clear()
        self._thread = threading.Thread(target=self._run_loop, name="storeguard-retention", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_evt.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _run_loop(self) -> None:
        while not self._stop_evt.is_set():
            self.prune_now()
            self._stop_evt.wait(3600.0)

    def prune_now(self, *, now_epoch: Optional[float] = None) -> int:
        removed = 0
        now_ts = now_epoch if now_epoch is not None else time.time()
        with self._lock:
            if self.evidence_dir.is_dir():
                cutoff = now_ts - (self.retention_days * 86400.0)
                max_bytes = int(self.max_evidence_gb * (1024 ** 3))

                files: List[Tuple[float, int, Path]] = []
                for p in self.evidence_dir.rglob("*"):
                    if p.is_file() and ".tmp" not in p.name:
                        st = p.stat()
                        files.append((st.st_mtime, st.st_size, p))

                files.sort(key=lambda item: item[0])  # oldest first
                total_bytes = sum(sz for _, sz, _ in files)

                for mtime, sz, path in files:
                    if mtime < cutoff or total_bytes > max_bytes:
                        try:
                            path.unlink()
                            total_bytes -= sz
                            removed += 1
                        except OSError:
                            pass

            removed += self._prune_logs_unlocked(now_ts)
            return removed

    def prune_logs_now(self, *, now_epoch: Optional[float] = None) -> int:
        now_ts = now_epoch if now_epoch is not None else time.time()
        with self._lock:
            return self._prune_logs_unlocked(now_ts)

    def _prune_logs_unlocked(self, now_ts: float) -> int:
        if self.logs_dir is None or not self.logs_dir.is_dir():
            return 0
        log_cutoff = now_ts - (self.log_retention_days * 86400.0)
        max_log_bytes = int(self.max_logs_mb * 1024 * 1024)
        removed = 0

        files: List[Tuple[float, int, Path]] = []
        for p in self.logs_dir.rglob("*"):
            if p.is_file() and ".tmp" not in p.name:
                try:
                    st = p.stat()
                    files.append((st.st_mtime, st.st_size, p))
                except OSError:
                    pass

        files.sort(key=lambda item: item[0])  # oldest first
        total_bytes = sum(sz for _, sz, _ in files)

        for mtime, sz, path in files:
            if path.name in self._ACTIVE_LOG_FILES:
                continue
            if mtime < log_cutoff or total_bytes > max_log_bytes:
                try:
                    path.unlink()
                    total_bytes -= sz
                    removed += 1
                except OSError:
                    pass

        # Cap oversized active vlm_calls.jsonl (>20 MB) to latest 10 MB of lines
        jsonl_path = self.logs_dir / "vlm_calls.jsonl"
        if jsonl_path.is_file():
            try:
                sz = jsonl_path.stat().st_size
                if sz > 20 * 1024 * 1024:
                    with open(jsonl_path, "rb") as f:
                        f.seek(max(0, sz - 10 * 1024 * 1024))
                        tail = f.read()
                    nl = tail.find(b"\n")
                    if nl >= 0:
                        tail = tail[nl + 1:]
                    tmp = jsonl_path.with_suffix(".jsonl.tmp")
                    tmp.write_bytes(tail)
                    tmp.replace(jsonl_path)
            except OSError:
                pass

        # Best-effort truncate oversized active .log files if still over max_log_bytes
        for name in ("ai_engine.log", "desktop_app.log"):
            lp = self.logs_dir / name
            if lp.is_file():
                try:
                    if lp.stat().st_size > max_log_bytes:
                        with open(lp, "r+b") as f:
                            f.truncate(0)
                except OSError:
                    pass

        return removed

logger = logging.getLogger("apex_vision.sdk.media")


class VlmAuditLogger:
    """Appends non-secret VLM request/verdict/error records to runtime_data/logs/vlm_calls.jsonl."""

    def __init__(self, logs_dir: str | Path):
        self.logs_dir = Path(logs_dir)
        self.jsonl_path = self.logs_dir / "vlm_calls.jsonl"
        self._lock = threading.Lock()

    def log_verdict(
        self,
        *,
        candidate: Dict[str, Any],
        provider: str,
        model_name: str,
        decision: str,
        conf_pct: float,
        threshold_pct: float,
        suppression_reasons: Optional[List[str]] = None,
        verdict: Optional[Dict[str, Any]] = None,
        event_id: str = "",
        latency_sec: Optional[float] = None,
    ) -> None:
        rec = self._base_record(
            event="VLM_VERDICT",
            candidate=candidate,
            provider=provider,
            model_name=model_name,
            decision=decision,
            latency_sec=latency_sec,
        )
        rec.update(
            {
                "event_id": event_id,
                "confidence_pct": round(float(conf_pct), 2),
                "threshold_pct": round(float(threshold_pct), 2),
                "suppression_reasons": list(suppression_reasons or []),
                "verdict": dict(verdict or {}),
            }
        )
        self._append(rec)
        logger.info(
            "VLM %s cam=%s track=#%s mode=%s cat=%s conf=%.1f%% dest=%s latency=%s reasons=%s",
            decision,
            rec["camera_id"],
            rec["track_id"],
            rec["trigger_mode"],
            (verdict or {}).get("behavior_category", ""),
            conf_pct,
            (verdict or {}).get("visible_destination", ""),
            f"{latency_sec:.2f}s" if latency_sec is not None else "n/a",
            ",".join(rec["suppression_reasons"]) or "none",
        )

    def log_error(
        self,
        *,
        candidate: Dict[str, Any],
        provider: str,
        model_name: str,
        error_msg: str,
        grid_path: str = "",
        latency_sec: Optional[float] = None,
    ) -> None:
        rec = self._base_record(
            event="VLM_ERROR",
            candidate=candidate,
            provider=provider,
            model_name=model_name,
            decision="VLM_ERROR",
            latency_sec=latency_sec,
        )
        rec.update(
            {
                "error": str(error_msg or ""),
                "grid_path": str(grid_path or ""),
            }
        )
        self._append(rec)
        logger.warning(
            "VLM_ERROR cam=%s track=#%s provider=%s model=%s latency=%s err=%s",
            rec["camera_id"],
            rec["track_id"],
            provider,
            model_name,
            f"{latency_sec:.2f}s" if latency_sec is not None else "n/a",
            rec["error"],
        )

    @staticmethod
    def _base_record(
        *,
        event: str,
        candidate: Dict[str, Any],
        provider: str,
        model_name: str,
        decision: str,
        latency_sec: Optional[float],
    ) -> Dict[str, Any]:
        lat = latency_sec if latency_sec is not None else candidate.get("_vlm_latency_sec")
        return {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "event": event,
            "camera_id": str(candidate.get("camera_id", "cam")),
            "camera_name": str(candidate.get("camera_name", "")),
            "track_id": int(candidate.get("track_id", 0)),
            "trigger_mode": str(candidate.get("trigger_mode") or "shelf_reach_and_delta"),
            "behaviors": list(candidate.get("behaviors") or []),
            "shelf_delta_status": str(candidate.get("shelf_delta_status") or "none"),
            "shelf_delta_score": float(candidate.get("shelf_delta_score") or 0.0),
            "frame_count": len(candidate.get("sequence_frames") or []),
            "media_mode": str(candidate.get("_vlm_media_mode") or ""),
            "provider": str(provider or ""),
            "model_name": str(model_name or ""),
            "latency_sec": round(float(lat), 3) if lat is not None else None,
            "decision": decision,
        }

    def log_decision(
        self,
        *,
        candidate: Dict[str, Any],
        provider: str,
        model_name: str,
        resolution: str,
        escalated: bool,
        reason: str,
        answers: Optional[Dict[str, Any]] = None,
        noul_prob: Optional[float] = None,
        score_val: Optional[float] = None,
        latency_sec: Optional[float] = None,
        error_msg: str = "",
    ) -> None:
        rec = self._base_record(
            event="DECISION_GATE",
            candidate=candidate,
            provider=provider,
            model_name=model_name,
            decision="ESCALATE" if escalated else ("ERROR_DROP" if error_msg else "REJECT"),
            latency_sec=latency_sec,
        )
        rec.update(
            {
                "resolution": str(resolution or "low"),
                "escalated": bool(escalated),
                "reason": str(reason or ""),
                "noul_prob": round(float(noul_prob), 4) if noul_prob is not None else None,
                "score_val": round(float(score_val), 4) if score_val is not None else None,
                "answers": dict(answers or {}),
                "error": str(error_msg or ""),
            }
        )
        self._append(rec)

    def _rotate_if_needed(self, max_bytes: int = 5 * 1024 * 1024, backups: int = 3) -> None:
        try:
            if not self.jsonl_path.exists() or self.jsonl_path.stat().st_size < max_bytes:
                return
            for i in range(backups, 0, -1):
                src = self.jsonl_path.with_name(f"{self.jsonl_path.name}.{i}")
                if i == backups and src.exists():
                    src.unlink(missing_ok=True)
                elif src.exists():
                    src.replace(self.jsonl_path.with_name(f"{self.jsonl_path.name}.{i + 1}"))
            self.jsonl_path.replace(self.jsonl_path.with_name(f"{self.jsonl_path.name}.1"))
        except Exception:
            pass

    def _append(self, rec: Dict[str, Any]) -> None:
        line = json.dumps(rec, ensure_ascii=False)
        with self._lock:
            try:
                self.logs_dir.mkdir(parents=True, exist_ok=True)
                self._rotate_if_needed()
                with self.jsonl_path.open("a", encoding="utf-8") as fh:
                    fh.write(line + "\n")
            except Exception:
                pass
