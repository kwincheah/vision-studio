"""Tests for Phase 1 stability/stall fixes and Phase 2 plugin hardening + word-first UI."""
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest

from apex_vision.core.base_tool import ToolExecutionResult, ToolStatus, VisionToolBase
from apex_vision.core.controller import ImagePool, RunEngine
from apex_vision.core.pipeline import SolutionManager, VisionPipeline
from apex_vision.core.registry import CATEGORY_ORDER, _TOOL_REGISTRY, create_tool_instance, register_tool, unregister_tool
from test_qml_interaction import fresh, ui  # noqa: F401


# =============================================================================
# Phase 1: Stability, Stall Prevention & Thread-Safety Tests
# =============================================================================

def test_batch_broker_mixed_shapes_fail_instead_of_deadlocking():
    root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if not os.path.isdir(os.path.join(root_dir, "plugins", "theft_recognition_plugin")):
        pytest.skip("External theft_recognition_plugin not installed")
    from plugins.theft_recognition_plugin.batch_broker import DynamicBatchBroker

    def fake_run(arr):
        return np.zeros((arr.shape[0], 4), dtype=np.float32)

    broker = DynamicBatchBroker(
        fake_run,
        max_batch=4,
        max_wait_ms=40.0,
        supports_dynamic_batch=True,
    )
    try:
        a = np.zeros((1, 3, 16, 16), dtype=np.float32)
        b = np.zeros((1, 3, 32, 32), dtype=np.float32)
        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(broker.submit, a)
            f2 = pool.submit(broker.submit, b)
            with pytest.raises(ValueError):
                f1.result(timeout=3.0)
            with pytest.raises(ValueError):
                f2.result(timeout=3.0)
    finally:
        broker.stop()


def test_run_engine_finish_clears_flags_when_pipeline_replaced_mid_run():
    p1 = VisionPipeline(name="Flow1")
    p2 = VisionPipeline(name="Flow1")
    sol = SolutionManager()
    engine = RunEngine(
        get_pipeline=lambda: p2,
        get_solution=lambda: sol,
        pool=ImagePool(),
        is_async=lambda: False,
    )
    engine.strip_active = True
    engine.live = True
    engine.stopping = True
    engine._finish({"pipeline": p1, "results": {}, "script_error": None, "failure": None, "total_ms": 1.0})
    assert engine.strip_active is False
    assert engine.live is False
    assert engine.stopping is False
    assert engine.is_strip_busy() is False


def test_pipeline_cancel_event_and_empty_group_timeout():
    pipe = VisionPipeline(name="FlowCancel")
    pipe.flow_timeout_ms = 50.0
    grp = create_tool_instance("Group", instance_id="grp_1", name="EmptyLoop")
    pipe.add_node(grp)
    grp.set_param("loop_enable", True)
    grp.set_param("loop_start", 0)
    grp.set_param("loop_end", 100000)
    grp.set_param("interval_ms", 10.0)

    t0 = time.perf_counter()
    results = pipe.execute_flow()
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert "grp_1" in results
    assert elapsed_ms < 500.0

    # Cancel event interrupts sleep immediately
    pipe2 = VisionPipeline(name="FlowCancel2")
    pipe2.flow_timeout_ms = 10000.0
    grp2 = create_tool_instance("Group", instance_id="grp_2", name="CancelLoop")
    pipe2.add_node(grp2)
    grp2.set_param("loop_enable", True)
    grp2.set_param("loop_start", 0)
    grp2.set_param("loop_end", 100)
    grp2.set_param("interval_ms", 5000.0)
    cancel = threading.Event()
    threading.Timer(0.05, cancel.set).start()
    t1 = time.perf_counter()
    pipe2.execute_flow(cancel_event=cancel)
    assert (time.perf_counter() - t1) < 1.0


def test_trigger_tool_executes_target_flow_and_blocks_cycles():
    sol = SolutionManager()
    f1 = sol.flows["Flow1"]
    f2 = sol.add_flow("Flow2")
    trig = create_tool_instance("Trigger", instance_id="trig_1")
    f1.add_node(trig)
    trig.set_param("target_flow", "Flow2")
    trig.set_param("require_signal_true", False)

    f2.add_node(create_tool_instance("Variable Calculation", instance_id="vc_2"))
    res = sol.trigger_flow("Flow1")
    assert res["trig_1"].status == ToolStatus.OK
    assert "Triggered sub-flow 'Flow2'" in res["trig_1"].message

    # Cycle: Flow2 -> Flow1
    trig2 = create_tool_instance("Trigger", instance_id="trig_2")
    f2.add_node(trig2)
    trig2.set_param("target_flow", "Flow1")
    trig2.set_param("require_signal_true", False)
    res_cycle = sol.trigger_flow("Flow1")
    assert res_cycle["trig_1"].status == ToolStatus.ERROR


def test_mvs_hardware_failure_returns_error_instead_of_emulation():
    from apex_vision.core.camera_manager import CameraDeviceInfo
    from apex_vision.core.mvs_sdk import MvsCameraDriver

    class _FakeDll:
        @staticmethod
        def MV_CC_GetOneFrameTimeout(*args, **kwargs):
            return 0x80000001  # non-MV_OK error

    class _FakeLoader:
        is_sdk_available = True
        dll = _FakeDll()

    dev = CameraDeviceInfo(device_id="mvs_hw_1", name="TestMVS", camera_type="Industrial GigE")
    drv = MvsCameraDriver(dev)
    drv.sdk_loader = _FakeLoader()
    drv.is_connected = True
    drv.is_hardware_active = True
    drv.handle = object()
    ok, frame, msg = drv.capture_frame(timeout_ms=50.0)
    assert ok is False
    assert frame is None
    assert "failed" in msg.lower()


def test_flow_agent_cancel_skips_get_final_message():
    from apex_vision.flowgen.agent import FlowAgent

    class _FakeStream:
        def __init__(self, agent):
            self._agent = agent
            self.final_called = False
            self.closed = False

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        @property
        def text_stream(self):
            yield "hello "
            self._agent.cancel()
            yield "world"

        def get_final_message(self):
            self.final_called = True
            raise AssertionError("get_final_message must not be called after cancel()")

        def close(self):
            self.closed = True

    agent = FlowAgent("fake-key", "fake-model", current_flow=lambda: {"modules": [], "links": []})
    fake_stream = _FakeStream(agent)

    class _FakeMessages:
        def stream(self, **kwargs):
            return fake_stream

    class _FakeClient:
        messages = _FakeMessages()

    agent._client = _FakeClient()
    events = []
    agent.run_turn("build a flow", events.append)
    assert fake_stream.final_called is False
    assert fake_stream.closed is True
    assert any(e.get("type") == "notice" and "Stopped" in e.get("message", "") for e in events)


# =============================================================================
# Phase 2: Plugin Loader Hardening & Word-First Grouped UI Tests
# =============================================================================

def test_plugin_manager_hardening(tmp_path):
    from apex_vision.sdk.manager import PluginManager, PluginState

    dir1 = tmp_path / "dir1"
    dir2 = tmp_path / "dir2"
    dir1.mkdir()
    dir2.mkdir()

    # 1. Plugin with ordered tools + built-in collision attempt
    p_dir = dir1 / "ordered_test_plugin"
    p_dir.mkdir()
    (p_dir / "plugin.json").write_text(json.dumps({
        "id": "ordered_test_plugin",
        "name": "Ordered Test Plugin",
        "version": "1.2.3",
        "author": "QA",
        "category": "Custom QA",
        "min_sdk_version": "1.0.0",
        "color": "#38bdf8",
    }), encoding="utf-8")
    (p_dir / "__init__.py").write_text(
        "from apex_vision.sdk import IVisionPlugin, PluginMetadata, PluginToolBase\n"
        "from apex_vision.core.base_tool import ToolExecutionResult, ToolStatus\n"
        "class ZebraTool(PluginToolBase):\n"
        "    tool_name = 'ZebraFirst'\n"
        "    category = 'Custom QA'\n"
        "    def execute(self, ctx): return ToolExecutionResult(ToolStatus.OK)\n"
        "class AlphaTool(PluginToolBase):\n"
        "    tool_name = 'AlphaSecond'\n"
        "    category = 'Custom QA'\n"
        "    def execute(self, ctx): return ToolExecutionResult(ToolStatus.OK)\n"
        "class ClobberTool(PluginToolBase):\n"
        "    tool_name = 'Image Source'\n"
        "    def execute(self, ctx): return ToolExecutionResult(ToolStatus.OK)\n"
        "class OrderedPlugin(IVisionPlugin):\n"
        "    @classmethod\n"
        "    def get_metadata(cls): return PluginMetadata('ordered_test_plugin', 'Ordered Test Plugin', '1.2.3', 'QA')\n"
        "    @classmethod\n"
        "    def register_tools(cls): return [ZebraTool, AlphaTool, ClobberTool]\n",
        encoding="utf-8",
    )

    # Duplicate copy in dir2 should be skipped on discover_and_load_all(reload=True)
    p_dup = dir2 / "ordered_test_plugin"
    p_dup.mkdir()
    (p_dup / "plugin.json").write_text(json.dumps({
        "id": "ordered_test_plugin",
        "name": "Shadow Copy",
        "version": "0.0.1",
        "author": "Shadow",
    }), encoding="utf-8")
    (p_dup / "__init__.py").write_text("", encoding="utf-8")

    # Broken plugin should clean up sys.path
    bad_dir = dir1 / "broken_plugin"
    bad_dir.mkdir()
    (bad_dir / "plugin.json").write_text(json.dumps({
        "id": "broken_plugin",
        "name": "Broken",
        "version": "1.0.0",
        "author": "QA",
    }), encoding="utf-8")
    (bad_dir / "__init__.py").write_text("raise RuntimeError('boom')\n", encoding="utf-8")

    pm = PluginManager(plugin_dirs=[str(dir1), str(dir2)])
    try:
        pm.discover_and_load_all(reload=True)
        rec = pm.get_plugin("ordered_test_plugin")
        assert rec is not None and rec.state == PluginState.LOADED
        assert rec.metadata.name == "Ordered Test Plugin"  # dir1 won, not dir2
        assert [t.tool_name for t in rec.tools] == ["ZebraFirst", "AlphaSecond"]
        assert all(t.plugin_id == "ordered_test_plugin" for t in rec.tools)
        # Built-in Image Source was NOT clobbered
        assert _TOOL_REGISTRY["Image Source"].plugin_id == "builtin"

        bad_rec = pm.get_plugin("broken_plugin")
        assert bad_rec is not None and bad_rec.state == PluginState.ERROR
        assert str(bad_dir) not in sys.path
    finally:
        pm.unload_plugin("ordered_test_plugin")
        unregister_tool("ZebraFirst")
        unregister_tool("AlphaSecond")


def test_qml_backend_groups_plugins_and_renders_word_first_flyout(ui):
    pytest.importorskip("PyQt6.QtQml")
    from apex_vision.sdk.manager import PluginManager

    PluginManager.get_instance().discover_and_load_all()
    ui.be.toolsChanged()
    ui.settle()
    cats = ui.be.toolCategories
    # 14 built-in categories + 1 consolidated Plugins entry
    assert len(cats) == len(CATEGORY_ORDER) + 1
    assert cats[-1]["name"] == "Plugins"
    assert cats[-1]["icon"] == "plugin"
    assert cats[-1]["isPluginCategory"] is True
    assert cats[-1]["pluginCount"] >= 2
    groups = cats[-1]["pluginGroups"]
    assert any(g["pluginId"] == "add_offset_example" for g in groups)
    assert any(g["pluginId"] == "sample_sobel_edge_plugin" for g in groups)

    # Open Plugins category in QML ToolFlyout
    ui.main.setProperty("railCategory", len(cats) - 1)
    ui.settle()
    flyout = next(c for c in ui.of_type("ToolFlyout"))
    assert flyout.property("isPluginView") is True
    assert flyout.width() == 290

    # Mode switching: plugin -> domain -> alpha
    flyout.setProperty("pluginViewMode", "domain")
    ui.settle()
    flyout.setProperty("pluginViewMode", "alpha")
    ui.settle()

    # Unified search across plugin tool names / tags
    flyout.setProperty("filter", "sobel")
    ui.settle()
    results = flyout.searchResults()
    if hasattr(results, "toVariant"):
        results = results.toVariant()
    assert any("Sobel" in r["name"] for r in results)

    ui.main.setProperty("railCategory", -1)
    ui.settle()
