"""Reusable, provider-extensible Decision Gate engine (Google Gemini Decisions API + Dry-Run)."""
from __future__ import annotations

from abc import ABC, abstractmethod
import base64
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
import json
import os
import threading
import time
from typing import Any, Callable, Deque, Dict, List, Optional, Sequence, Tuple
import urllib.error
import urllib.request


DEFAULT_NOUL_INSTRUCTIONS = (
    "Does this video clip show a shopper concealing a store item into a personal bag, "
    "pocket, or clothing without returning it to the shelf or placing it into a store basket?"
)
DEFAULT_NOUL_TRUE_CRITERIA = (
    "A store item is visibly taken or held and placed into a personal bag, pocket, or under clothing."
)
DEFAULT_NOUL_FALSE_CRITERIA = (
    "Normal browsing, returning items to the shelf, placing items into a store basket or cart, "
    "carrying items openly, or store staff placing stock ONTO shelves."
)
DEFAULT_WORKER_INSTRUCTIONS = (
    "Is the person clearly a store employee actively restocking merchandise ONTO a shelf "
    "(placing multiple items from a stock cart/crate onto shelves or facing/aligning shelf rows) "
    "rather than a customer?"
)
DEFAULT_WORKER_TRUE_CRITERIA = (
    "The person is clearly a store employee putting items ONTO the shelf or aligning/facing shelf stock."
)
DEFAULT_WORKER_FALSE_CRITERIA = (
    "The person is a customer removing store items from a shelf and concealing them into a personal bag, pocket, or clothing."
)
DEFAULT_SCORE_INSTRUCTIONS = (
    "Rate the likelihood of active shoplifting concealment visible in this video clip."
)
DEFAULT_SCORE_RUBRIC: List[str] = [
    "Normal browsing, empty hands, staff restocking, or placing item in store basket/cart",
    "Ambiguous or occluded hand movement near body with no clear item concealment",
    "Store item held near personal bag or clothing with plausible concealment motion",
    "Clear removal of store item and physical concealment into personal bag, pocket, or clothing",
]


def normalize_decision_resolution(val: Any) -> str:
    s = str(val or "high").strip().lower()
    if s in ("low", "medium", "high"):
        return s
    return "high"


@dataclass
class DecisionQuestion:
    """Single structured question for the Decisions API (noul, choice, or score)."""

    type: str
    instructions: str
    criteria: Any = None

    def to_api_dict(self) -> Dict[str, Any]:
        q_type = str(self.type or "noul").strip().lower()
        if q_type not in ("noul", "choice", "score"):
            raise ValueError(f"Unsupported decision question type: {q_type!r}")
        payload: Dict[str, Any] = {
            "type": q_type,
            "instructions": str(self.instructions or "").strip(),
        }
        if self.criteria is not None:
            payload["criteria"] = self.criteria
        return payload


@dataclass
class DecisionConfig:
    enabled: bool = False
    provider: str = "google"
    model_name: str = "gemini-decision-1"
    api_key: str = ""
    fallback_api_key: str = ""
    resolution: str = "high"
    timeout_sec: float = 30.0
    max_concurrent: int = 3
    noul_threshold: float = 0.50
    score_threshold: float = 1.85
    choice_positive_labels: Tuple[str, ...] = ("personal_bag_or_clothing", "concealment")
    fail_open: bool = False
    noul_instructions: str = DEFAULT_NOUL_INSTRUCTIONS
    noul_true_criteria: str = DEFAULT_NOUL_TRUE_CRITERIA
    noul_false_criteria: str = DEFAULT_NOUL_FALSE_CRITERIA
    score_instructions: str = DEFAULT_SCORE_INSTRUCTIONS
    score_rubric: List[str] = field(default_factory=lambda: list(DEFAULT_SCORE_RUBRIC))
    custom_questions_json: str = ""
    dry_run_noul: float = 0.85
    dry_run_score: float = 2.5

    def resolve_api_key(self) -> str:
        for candidate in (self.api_key, self.fallback_api_key, os.environ.get("GEMINI_API_KEY", ""), os.environ.get("GOOGLE_API_KEY", "")):
            s = str(candidate or "").strip()
            if s:
                return s
        return ""

    def build_questions(self) -> Dict[str, Dict[str, Any]]:
        raw_custom = str(self.custom_questions_json or "").strip()
        if raw_custom:
            try:
                parsed = json.loads(raw_custom)
                if isinstance(parsed, dict) and parsed:
                    out: Dict[str, Dict[str, Any]] = {}
                    for qid, qdef in parsed.items():
                        if not isinstance(qdef, dict):
                            continue
                        q = DecisionQuestion(
                            type=str(qdef.get("type", "noul")),
                            instructions=str(qdef.get("instructions", "")),
                            criteria=qdef.get("criteria"),
                        )
                        out[str(qid)] = q.to_api_dict()
                    if out:
                        return out
            except Exception:
                pass

        rubric = [str(r).strip() for r in (self.score_rubric or []) if str(r).strip()]
        if len(rubric) < 2:
            rubric = list(DEFAULT_SCORE_RUBRIC)

        noul_q = DecisionQuestion(
            type="noul",
            instructions=str(self.noul_instructions or DEFAULT_NOUL_INSTRUCTIONS).strip(),
            criteria={
                "true_description": str(self.noul_true_criteria or DEFAULT_NOUL_TRUE_CRITERIA).strip(),
                "false_description": str(self.noul_false_criteria or DEFAULT_NOUL_FALSE_CRITERIA).strip(),
            },
        )
        score_q = DecisionQuestion(
            type="score",
            instructions=str(self.score_instructions or DEFAULT_SCORE_INSTRUCTIONS).strip(),
            criteria=rubric,
        )
        worker_q = DecisionQuestion(
            type="noul",
            instructions=DEFAULT_WORKER_INSTRUCTIONS,
            criteria={
                "true_description": DEFAULT_WORKER_TRUE_CRITERIA,
                "false_description": DEFAULT_WORKER_FALSE_CRITERIA,
            },
        )
        return {
            "concealment_attempt": noul_q.to_api_dict(),
            "suspicion_level": score_q.to_api_dict(),
            "worker_restocking": worker_q.to_api_dict(),
        }


@dataclass
class DecisionResult:
    answers: Dict[str, Dict[str, Any]]
    escalate: bool
    reason: str
    noul_prob: Optional[float] = None
    score_val: Optional[float] = None
    choice_val: Optional[str] = None
    confidence: Optional[float] = None
    latency_sec: float = 0.0
    usage: Dict[str, Any] = field(default_factory=dict)
    provider: str = "google"
    model_name: str = "gemini-decision-1"
    error: str = ""


def build_video_decision_input(mp4_bytes: bytes, resolution: str = "low") -> List[Dict[str, Any]]:
    """Build unbiased Decisions API video input with zero Stage 1 metadata."""
    if not mp4_bytes:
        raise ValueError("mp4_bytes must be non-empty")
    res = normalize_decision_resolution(resolution)
    return [
        {
            "type": "video",
            "data": base64.b64encode(mp4_bytes).decode("ascii"),
            "mime_type": "video/mp4",
            "resolution": res,
        }
    ]


def _normalize_answers(raw_answers: Any) -> Dict[str, Dict[str, Any]]:
    """Normalize SDK Answer objects or raw JSON dicts into plain Python dicts."""
    out: Dict[str, Dict[str, Any]] = {}
    if not isinstance(raw_answers, dict):
        return out
    for qid, ans in raw_answers.items():
        if isinstance(ans, dict):
            d = dict(ans)
        elif hasattr(ans, "model_dump"):
            d = ans.model_dump(exclude_none=True)
        else:
            d = {}
            for attr in ("type", "noul", "choice", "score", "confidence", "probabilities", "legend"):
                val = getattr(ans, attr, None)
                if val is not None:
                    d[attr] = val
        out[str(qid)] = d
    return out


def evaluate_decision_escalation(
    answers: Dict[str, Dict[str, Any]],
    cfg: DecisionConfig,
) -> Tuple[bool, str, Optional[float], Optional[float], Optional[str], Optional[float]]:
    """Evaluate normalized Decisions API answers against configured thresholds."""
    noul_prob: Optional[float] = None
    score_val: Optional[float] = None
    choice_val: Optional[str] = None
    max_conf: Optional[float] = None
    reasons: List[str] = []

    noul_thr = float(cfg.noul_threshold)
    score_thr = float(cfg.score_threshold)
    pos_choices = {str(c).strip().lower() for c in (cfg.choice_positive_labels or ()) if str(c).strip()}

    for qid, ans in (answers or {}).items():
        if str(qid) == "worker_restocking":
            continue
        q_type = str(ans.get("type") or "").strip().lower()
        conf = ans.get("confidence")
        if conf is not None:
            try:
                cf = float(conf)
                max_conf = cf if max_conf is None else max(max_conf, cf)
            except (TypeError, ValueError):
                pass

        if q_type == "noul" or "noul" in ans:
            try:
                p = float(ans.get("noul", 0.0))
                noul_prob = p if noul_prob is None else max(noul_prob, p)
                if p >= noul_thr:
                    reasons.append(f"{qid}:noul={p:.2f}>={noul_thr:.2f}")
            except (TypeError, ValueError):
                pass
        if q_type == "score" or "score" in ans:
            try:
                sc = float(ans.get("score", 0.0))
                score_val = sc if score_val is None else max(score_val, sc)
                if sc >= score_thr:
                    reasons.append(f"{qid}:score={sc:.2f}>={score_thr:.2f}")
            except (TypeError, ValueError):
                pass
        if q_type == "choice" or "choice" in ans:
            ch = str(ans.get("choice") or "").strip()
            if ch:
                choice_val = ch
                try:
                    ch_conf = float(ans.get("confidence") or 0.0)
                except (TypeError, ValueError):
                    ch_conf = 0.0
                if ch.lower() in pos_choices and ch_conf >= noul_thr:
                    reasons.append(f"{qid}:choice={ch}({ch_conf:.2f})")

    worker_ans = (answers or {}).get("worker_restocking")
    if isinstance(worker_ans, dict):
        try:
            wp = float(worker_ans.get("noul", 0.0))
        except (TypeError, ValueError):
            wp = 0.0
        if wp >= 0.75 and (noul_prob is None or noul_prob < noul_thr):
            return False, f"worker_restocking(p={wp:.2f})", noul_prob, score_val, choice_val, wp

    escalate = bool(reasons)
    reason = "; ".join(reasons) if reasons else (
        f"below_threshold(noul={noul_prob}, score={score_val}, choice={choice_val})"
    )
    return escalate, reason, noul_prob, score_val, choice_val, max_conf


class BaseDecisionProvider(ABC):
    """Provider abstraction so additional decision backends can be plugged in."""

    @abstractmethod
    def evaluate(
        self,
        input_items: List[Dict[str, Any]],
        questions: Dict[str, Dict[str, Any]],
        cfg: DecisionConfig,
    ) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
        """Return (normalized_answers, usage_dict)."""


class GoogleDecisionProvider(BaseDecisionProvider):
    """Calls Google Gemini Decisions API via google-genai >= 3.2 SDK or v1beta REST fallback."""

    REST_URL = "https://generativelanguage.googleapis.com/v1beta/decisions"

    def evaluate(
        self,
        input_items: List[Dict[str, Any]],
        questions: Dict[str, Dict[str, Any]],
        cfg: DecisionConfig,
    ) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
        api_key = cfg.resolve_api_key()
        if not api_key:
            raise RuntimeError("Missing Google Gemini API key for Decision Gate")

        model_name = str(cfg.model_name or "gemini-decision-1").strip() or "gemini-decision-1"

        try:
            from google import genai  # type: ignore

            client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
            decisions_res = getattr(client, "decisions", None)
            if decisions_res is not None and callable(getattr(decisions_res, "create", None)):
                resp = decisions_res.create(
                    model=model_name,
                    input=input_items,
                    questions=questions,
                )
                answers = _normalize_answers(getattr(resp, "answers", None))
                usage_obj = getattr(resp, "usage", None)
                usage = usage_obj.model_dump(exclude_none=True) if hasattr(usage_obj, "model_dump") else (dict(usage_obj) if isinstance(usage_obj, dict) else {})
                return answers, usage
        except ImportError:
            pass

        # REST fallback (v1beta/decisions) when google-genai < 3.2 or unavailable
        payload = json.dumps({
            "model": model_name,
            "input": input_items,
            "questions": questions,
        }).encode("utf-8")
        req = urllib.request.Request(
            self.REST_URL,
            data=payload,
            headers={
                "x-goog-api-key": api_key,
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=max(5.0, float(cfg.timeout_sec or 30.0))) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"Decisions API HTTP {exc.code}: {body}") from exc

        answers = _normalize_answers(data.get("answers"))
        usage = dict(data.get("usage") or {}) if isinstance(data.get("usage"), dict) else {}
        return answers, usage


class DryRunDecisionProvider(BaseDecisionProvider):
    """Deterministic local provider for unit tests and offline dry runs."""

    def evaluate(
        self,
        input_items: List[Dict[str, Any]],
        questions: Dict[str, Dict[str, Any]],
        cfg: DecisionConfig,
    ) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
        answers: Dict[str, Dict[str, Any]] = {}
        for qid, qdef in (questions or {}).items():
            qt = str(qdef.get("type") or "noul").lower()
            if qt == "noul":
                p = max(0.01, min(0.99, float(cfg.dry_run_noul)))
                answers[qid] = {"type": "noul", "noul": p, "confidence": max(p, 1.0 - p)}
            elif qt == "score":
                sc = float(cfg.dry_run_score)
                answers[qid] = {"type": "score", "score": sc, "confidence": 0.9}
            elif qt == "choice":
                crit = qdef.get("criteria")
                first_choice = next(iter(crit.keys()), "unclear") if isinstance(crit, dict) else "unclear"
                answers[qid] = {"type": "choice", "choice": first_choice, "confidence": 0.9}
        return answers, {"total_input_tokens": 0, "total_output_tokens": 0, "total_tokens": 0}


_PROVIDERS: Dict[str, BaseDecisionProvider] = {
    "google": GoogleDecisionProvider(),
    "gemini": GoogleDecisionProvider(),
    "dry_run": DryRunDecisionProvider(),
}


def register_decision_provider(name: str, provider: BaseDecisionProvider) -> None:
    _PROVIDERS[str(name or "").strip().lower()] = provider


def get_decision_provider(name: str) -> BaseDecisionProvider:
    key = str(name or "google").strip().lower()
    if key not in _PROVIDERS:
        raise ValueError(f"Unsupported Decision Gate provider: {name!r}")
    return _PROVIDERS[key]


def evaluate_decision_clip(
    mp4_bytes: bytes,
    cfg: DecisionConfig,
    *,
    input_items_override: Optional[List[Dict[str, Any]]] = None,
) -> DecisionResult:
    """Evaluate a 10s MP4 clip using only neutral questions and return a calibrated DecisionResult."""
    t0 = time.monotonic()
    prov_name = str(cfg.provider or "google").strip().lower() or "google"
    model_name = str(cfg.model_name or "gemini-decision-1").strip() or "gemini-decision-1"
    provider = get_decision_provider(prov_name)
    input_items = input_items_override if input_items_override is not None else build_video_decision_input(mp4_bytes, cfg.resolution)
    questions = cfg.build_questions()
    answers, usage = provider.evaluate(input_items, questions, cfg)
    escalate, reason, noul_p, score_v, choice_v, conf = evaluate_decision_escalation(answers, cfg)
    return DecisionResult(
        answers=answers,
        escalate=escalate,
        reason=reason,
        noul_prob=noul_p,
        score_val=score_v,
        choice_val=choice_v,
        confidence=conf,
        latency_sec=round(time.monotonic() - t0, 3),
        usage=usage,
        provider=prov_name,
        model_name=model_name,
    )


class DecisionGateWorker:
    """Bounded async worker executing Decision Gate evaluations without blocking frame inference."""

    def __init__(
        self,
        cfg: DecisionConfig,
        *,
        on_decision: Callable[[Any, DecisionResult], None],
        on_error: Callable[[Any, str, float], None],
        max_queue: int = 24,
    ):
        self._cfg = cfg
        self._on_decision = on_decision
        self._on_error = on_error
        self._max_concurrent = max(1, min(8, int(getattr(cfg, "max_concurrent", 3) or 3)))
        self._queue: Deque[Tuple[Any, bytes, Optional[DecisionConfig]]] = deque(maxlen=max(1, max_queue))
        self._inflight: Deque[Tuple[Future, Any, float]] = deque()
        self._cv = threading.Condition()
        self._stop = False
        self._executor = ThreadPoolExecutor(max_workers=self._max_concurrent, thread_name_prefix="apex-decision-gate")
        self._thread = threading.Thread(target=self._run, name="apex-decision-worker", daemon=True)
        self._thread.start()

    @property
    def queue_depth(self) -> int:
        with self._cv:
            return len(self._queue) + len(self._inflight)

    def update_config(self, cfg: DecisionConfig) -> None:
        with self._cv:
            self._cfg = cfg
            self._cv.notify_all()

    def submit(self, payload: Any, mp4_bytes: bytes, cfg_override: Optional[DecisionConfig] = None) -> None:
        with self._cv:
            self._queue.append((payload, mp4_bytes, cfg_override))
            self._cv.notify_all()

    def stop(self, timeout_sec: float = 3.0) -> None:
        with self._cv:
            self._stop = True
            self._cv.notify_all()
        if self._thread.is_alive():
            self._thread.join(timeout=timeout_sec)
        self._executor.shutdown(wait=False)

    def _run(self) -> None:
        while True:
            completed: Optional[Tuple[Future, Any, float]] = None
            with self._cv:
                while True:
                    while len(self._inflight) < self._max_concurrent and self._queue and not self._stop:
                        payload, mp4_bytes, cfg_item = self._queue.popleft()
                        cfg = cfg_item or self._cfg
                        fut = self._executor.submit(evaluate_decision_clip, mp4_bytes, cfg)
                        t_sub = time.monotonic()
                        fut.add_done_callback(lambda _f: self._notify())
                        self._inflight.append((fut, payload, t_sub))

                    for i, item in enumerate(self._inflight):
                        if item[0].done():
                            del self._inflight[i]
                            completed = item
                            break
                    if completed is not None:
                        break
                    if self._stop and not self._inflight:
                        return
                    self._cv.wait(timeout=0.5)

            fut, payload, t_sub = completed
            elapsed = round(time.monotonic() - t_sub, 3)
            try:
                result = fut.result()
                self._on_decision(payload, result)
            except Exception as exc:
                self._on_error(payload, str(exc), elapsed)

    def _notify(self) -> None:
        with self._cv:
            self._cv.notify_all()
