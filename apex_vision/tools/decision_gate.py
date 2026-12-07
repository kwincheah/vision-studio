"""Reusable Vision Studio node wrapping Google Gemini Decisions API (noul / choice / score)."""
from __future__ import annotations

import cv2
from typing import Any, Dict, List

from apex_vision.core.base_tool import DataType, ToolExecutionResult, ToolPort, ToolStatus, VisionToolBase
from apex_vision.core.decision_engine import (
    DEFAULT_NOUL_INSTRUCTIONS,
    DEFAULT_SCORE_INSTRUCTIONS,
    DecisionConfig,
    evaluate_decision_clip,
    normalize_decision_resolution,
)
from apex_vision.core.registry import register_tool


@register_tool
class DecisionGateTool(VisionToolBase):
    """Calibrated binary/choice/rubric Decision Gate node for Vision Studio flows."""

    tool_name = "Decision Gate"
    category = "Deep Learning"
    description = (
        "Evaluates a video clip, image, or text input with Google's Decisions API "
        "(gemini-decision-1) using noul, choice, and score questions."
    )

    def _init_ports(self):
        self.inputs["Video_Bytes"] = ToolPort("Video_Bytes", DataType.ANY, "Optional MP4 bytes to evaluate")
        self.inputs["Image"] = ToolPort("Image", DataType.IMAGE, "Optional image frame if no Video_Bytes supplied")
        self.inputs["Input_Text"] = ToolPort("Input_Text", DataType.STRING, "Optional text input if no media supplied")
        self.inputs["Triggered"] = ToolPort("Triggered", DataType.BOOLEAN, "Only evaluate when True (defaults True if omitted)")

        self.outputs["Passed"] = ToolPort("Passed", DataType.BOOLEAN, "True when decision meets escalation thresholds")
        self.outputs["Answers"] = ToolPort("Answers", DataType.ANY, "Raw calibrated answers dictionary")
        self.outputs["Confidence"] = ToolPort("Confidence", DataType.VALUE, "Noul/top confidence probability (0..1)")
        self.outputs["Score"] = ToolPort("Score", DataType.VALUE, "Score rubric value (if score question present)")
        self.outputs["Status"] = ToolPort("Status", DataType.STRING, "PASSED | REJECTED | BYPASSED | ERROR | IDLE")

    def _init_parameters(self):
        self.parameters = {
            "enabled": True,
            "provider": "google",
            "model_name": "gemini-decision-1",
            "api_key": "",
            "resolution": "high",
            "noul_threshold": 0.50,
            "score_threshold": 1.85,
            "fail_open": False,
            "timeout_sec": 30.0,
            "noul_instructions": DEFAULT_NOUL_INSTRUCTIONS,
            "score_instructions": DEFAULT_SCORE_INSTRUCTIONS,
            "questions_json": "",
        }
        self.parameter_choices = {
            "provider": ["google", "dry_run"],
            "model_name": ["gemini-decision-1"],
            "resolution": ["low", "medium", "high"],
        }

    def execute(self, context: Dict[str, Any]) -> ToolExecutionResult:
        triggered = context.get("Triggered")
        if triggered is not None and not bool(triggered):
            return ToolExecutionResult(
                status=ToolStatus.OK,
                message="Decision Gate idle",
                outputs={"Passed": False, "Answers": {}, "Confidence": 0.0, "Score": 0.0, "Status": "IDLE"},
            )

        enabled = bool(self.get_param("enabled", True))
        if not enabled:
            return ToolExecutionResult(
                status=ToolStatus.OK,
                message="Decision Gate bypassed (disabled)",
                outputs={"Passed": True, "Answers": {}, "Confidence": 1.0, "Score": 0.0, "Status": "BYPASSED"},
            )

        gctx = context.get("global") or {}
        globals_dict = gctx.get("globals") or {}
        if globals_dict.get("__vlm_dispatcher__") is not None:
            return ToolExecutionResult(
                status=ToolStatus.OK,
                message="Decision Gate delegated to async dispatcher",
                outputs={"Passed": True, "Answers": {}, "Confidence": 1.0, "Score": 0.0, "Status": "ASYNC_DELEGATED"},
            )

        cfg = DecisionConfig(
            enabled=True,
            provider=str(self.get_param("provider", "google") or "google"),
            model_name=str(self.get_param("model_name", "gemini-decision-1") or "gemini-decision-1"),
            api_key=str(self.get_param("api_key", "") or ""),
            resolution=normalize_decision_resolution(self.get_param("resolution", "high")),
            noul_threshold=float(self.as_float(self.get_param("noul_threshold", 0.50), 0.50)),
            score_threshold=float(self.as_float(self.get_param("score_threshold", 1.85), 1.85)),
            fail_open=bool(self.get_param("fail_open", False)),
            timeout_sec=float(self.as_float(self.get_param("timeout_sec", 30.0), 30.0)),
            noul_instructions=str(self.get_param("noul_instructions", DEFAULT_NOUL_INSTRUCTIONS) or DEFAULT_NOUL_INSTRUCTIONS),
            score_instructions=str(self.get_param("score_instructions", DEFAULT_SCORE_INSTRUCTIONS) or DEFAULT_SCORE_INSTRUCTIONS),
            custom_questions_json=str(self.get_param("questions_json", "") or ""),
        )

        video_bytes = context.get("Video_Bytes")
        img = context.get("Image")
        txt = context.get("Input_Text")

        input_override: List[Dict[str, Any]] | None = None
        mp4_bytes = b""
        if isinstance(video_bytes, (bytes, bytearray)) and len(video_bytes) > 0:
            mp4_bytes = bytes(video_bytes)
        elif img is not None:
            import base64
            ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])
            if not ok:
                return ToolExecutionResult(
                    status=ToolStatus.ERROR,
                    message="Failed to encode input image for Decision Gate",
                    outputs={"Passed": cfg.fail_open, "Answers": {}, "Confidence": 0.0, "Score": 0.0, "Status": "ERROR"},
                )
            input_override = [{
                "type": "image",
                "data": base64.b64encode(buf.tobytes()).decode("ascii"),
                "mime_type": "image/jpeg",
                "resolution": cfg.resolution,
            }]
        elif isinstance(txt, str) and txt.strip():
            input_override = [{"type": "text", "text": txt.strip()}]
        else:
            return ToolExecutionResult(
                status=ToolStatus.ERROR,
                message="Decision Gate requires Video_Bytes, Image, or Input_Text",
                outputs={"Passed": False, "Answers": {}, "Confidence": 0.0, "Score": 0.0, "Status": "ERROR"},
            )

        try:
            res = evaluate_decision_clip(mp4_bytes, cfg, input_items_override=input_override)
            status_lbl = "PASSED" if res.escalate else "REJECTED"
            return ToolExecutionResult(
                status=ToolStatus.OK,
                message=f"Decision Gate {status_lbl}: {res.reason}",
                outputs={
                    "Passed": bool(res.escalate),
                    "Answers": res.answers,
                    "Confidence": float(res.noul_prob if res.noul_prob is not None else (res.confidence or 0.0)),
                    "Score": float(res.score_val or 0.0),
                    "Status": status_lbl,
                },
            )
        except Exception as exc:
            return ToolExecutionResult(
                status=ToolStatus.OK if cfg.fail_open else ToolStatus.ERROR,
                message=f"Decision Gate error: {exc}",
                outputs={
                    "Passed": bool(cfg.fail_open),
                    "Answers": {},
                    "Confidence": 0.0,
                    "Score": 0.0,
                    "Status": "ERROR",
                },
            )
