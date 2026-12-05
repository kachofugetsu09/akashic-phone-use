"""前后台双模路由、同屏锁定、锁内接管门禁、主屏快照格式化与旧 Shell 兼容测试。"""
from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

import pytest
from pydantic import ValidationError


def _load_pkg():
    root = Path(__file__).resolve().parents[1]
    if "phone_fg_pkg" in sys.modules:
        return sys.modules["phone_fg_pkg"]
    spec = importlib.util.spec_from_file_location(
        "phone_fg_pkg",
        root / "__init__.py" if (root / "__init__.py").exists() else root / "contract.py",
        submodule_search_locations=[str(root)],
    )
    assert spec is not None and spec.loader is not None
    pkg = importlib.util.module_from_spec(spec)
    sys.modules["phone_fg_pkg"] = pkg
    for mod in ("contract", "safety", "events", "bridge", "server", "tools", "plugin"):
        m_spec = importlib.util.spec_from_file_location(f"phone_fg_pkg.{mod}", root / f"{mod}.py")
        assert m_spec is not None and m_spec.loader is not None
        module = importlib.util.module_from_spec(m_spec)
        sys.modules[f"phone_fg_pkg.{mod}"] = module
        m_spec.loader.exec_module(module)
    return pkg


_load_pkg()
from phone_fg_pkg.bridge import PhoneBridge, PhoneNodeError  # noqa: E402
from phone_fg_pkg.plugin import PhoneControl, wire_payload  # noqa: E402
from phone_fg_pkg.safety import format_screen_snapshot  # noqa: E402
from phone_fg_pkg.tools import (  # noqa: E402
    PhoneActionInput,
    PhoneDevicesTool,
    PhoneObserveInput,
)


async def _register_fake_node(
    bridge: PhoneBridge,
    *,
    device_id: str = "pixel-9",
    shell_version: str = "0.8.0",
    display_mode: str = "virtual_display",
    virtual_display_id: int | None = 3,
    supports_foreground: bool = True,
    foreground_allowed: bool = True,
    default_display_target: str | None = None,
    main_screen_interactive: bool | None = True,
    main_screen_locked: bool | None = False,
    main_foreground_package: str = "com.tencent.mm",
    takeover_reason: str | None = None,
    include_display_target_in_screen: bool = True,
    on_request=None,
):
    sent: list[dict[str, object]] = []
    session_box: list[object] = []

    async def send_json(frame: dict[str, object]) -> None:
        sent.append(frame)
        if frame.get("type") != "request":
            return
        req_id = str(frame["request_id"])
        op = str(frame["op"])
        payload = dict(frame.get("payload") or {})
        if on_request is not None:
            custom = on_request(req_id, op, payload, session_box[0])
            if custom is not None:
                bridge.handle_incoming(session_box[0], custom)
                return
        disp_req = payload.get("display", "auto")
        if disp_req == "foreground" or (disp_req == "auto" and display_mode == "accessibility_only"):
            screen: dict[str, object] = {
                "snapshot_ref": req_id,
                "display_id": 0,
                "screen_locked": bool(main_screen_locked),
                "width": 1008,
                "height": 2244,
                "rotation": 0,
                "package_name": main_foreground_package,
                "activity_name": ".ui.LauncherUI",
                "pip_state": "hidden",
                "audio_muted": False,
                "takeover_reason": None,
                "nodes": [{"ref": 10, "role": "button", "name": "发送", "clickable": True, "bounds": [10, 10, 100, 60]}],
            }
            if include_display_target_in_screen:
                screen["display_target"] = "foreground"
        else:
            screen = {
                "snapshot_ref": req_id,
                "display_id": virtual_display_id or 3,
                "screen_locked": False,
                "width": 1008,
                "height": 2244,
                "rotation": 0,
                "package_name": "com.android.settings",
                "activity_name": ".Settings",
                "pip_state": "running",
                "audio_muted": False,
                "nodes": [{"ref": 1, "role": "button", "name": "网络", "clickable": True, "bounds": [10, 10, 100, 60]}],
            }
            if include_display_target_in_screen:
                screen["display_target"] = "background"
        result = screen if op == "observe" else {"message": "ok", "screen": screen}
        bridge.handle_incoming(
            session_box[0],
            {"type": "response", "request_id": req_id, "ok": True, "result": result},
        )

    async def close_transport() -> None:
        return None

    hello: dict[str, object] = {
        "type": "hello",
        "supports_snapshot_ref": True,
        "supports_tree_v2": True,
        "supports_foreground": supports_foreground,
        "foreground_allowed": foreground_allowed,
        "device_id": device_id,
        "device_name": "Google Pixel 9 Pro XL",
        "model": "Pixel 9 Pro XL",
        "sdk_int": 36,
        "shell_version": shell_version,
        "display_mode": display_mode,
        "virtual_display_id": virtual_display_id,
        "main_foreground_package": main_foreground_package,
        "takeover_reason": takeover_reason,
    }
    if main_screen_interactive is not None:
        hello["main_screen_interactive"] = main_screen_interactive
    if main_screen_locked is not None:
        hello["main_screen_locked"] = main_screen_locked
    if default_display_target is not None:
        hello["default_display_target"] = default_display_target
    session = await bridge.register_node(hello, send_json=send_json, close_transport=close_transport)
    session_box.append(session)
    return session, sent


@pytest.mark.asyncio
async def test_foreground_observe_does_not_clobber_virtual_display_id_or_background_state():
    bridge = PhoneBridge()
    session, sent = await _register_fake_node(
        bridge,
        virtual_display_id=3,
        display_mode="virtual_display",
        takeover_reason="请在主屏完成验证",
    )

    snap_bg = await bridge.observe("pixel-9")
    assert snap_bg.display_target == "background"
    assert snap_bg.display_id == 3
    assert "后台屏 #3" in format_screen_snapshot(snap_bg)
    assert sent[-1]["payload"]["display"] == "background"

    snap_fg = await bridge.observe("pixel-9", display="foreground")
    assert snap_fg.display_target == "foreground"
    assert snap_fg.display_id == 0
    # 前台快照不能覆盖后台虚拟屏 ID、接管原因或 PiP 状态
    assert session.virtual_display_id == 3
    assert session.takeover_reason == "请在主屏完成验证"
    assert session.pip_state == "needs_you"
    rendered = format_screen_snapshot(snap_fg)
    assert "前台主屏 #0 [亮屏]" in rendered
    assert "TAKEOVER REQUIRED" not in rendered
    assert sent[-1]["payload"]["display"] == "foreground"


@pytest.mark.asyncio
async def test_state_update_virtual_display_id_handles_positive_null_and_zero():
    bridge = PhoneBridge()
    session, _ = await _register_fake_node(bridge, virtual_display_id=3)
    # 0 属于非法虚拟屏 ID，必须忽略而不能清除已有虚拟屏 ID
    bridge.handle_incoming(session, {"type": "state", "virtual_display_id": 0})
    assert session.virtual_display_id == 3
    # 正整数更新
    bridge.handle_incoming(session, {"type": "state", "virtual_display_id": 5})
    assert session.virtual_display_id == 5
    # 显式 null 才清除
    bridge.handle_incoming(session, {"type": "state", "virtual_display_id": None})
    assert session.virtual_display_id is None


@pytest.mark.asyncio
async def test_accessibility_only_defaults_to_foreground():
    bridge = PhoneBridge()
    session, sent = await _register_fake_node(
        bridge,
        display_mode="accessibility_only",
        virtual_display_id=None,
        foreground_allowed=True,
    )
    assert session.default_display_target == "foreground"
    snap = await bridge.observe("pixel-9")
    assert snap.display_target == "foreground"
    assert snap.display_id == 0
    # 锁内已把 auto 解析为明确的 foreground
    assert sent[-1]["payload"]["display"] == "foreground"


@pytest.mark.asyncio
async def test_legacy_shell_rejects_explicit_foreground_and_keeps_auto_compat():
    bridge = PhoneBridge()
    _, sent = await _register_fake_node(
        bridge,
        shell_version="0.7.5",
        supports_foreground=False,
        foreground_allowed=False,
        include_display_target_in_screen=False,
    )

    with pytest.raises(PhoneNodeError, match="0.8.0"):
        await bridge.observe("pixel-9", display="foreground")

    with pytest.raises(PhoneNodeError, match="0.8.0"):
        await bridge.perform_action("pixel-9", {"action": "back", "display": "foreground"})

    snap = await bridge.observe("pixel-9")
    assert snap.display_target == "background"
    assert "display" not in sent[-1]["payload"]

    summary, act_snap = await bridge.perform_action("pixel-9", {"action": "back"})
    assert summary == "ok"
    assert act_snap is not None and act_snap.display_target == "background"
    assert "display" not in sent[-1]["payload"]


@pytest.mark.asyncio
async def test_foreground_action_bypasses_background_takeover_gate_but_background_stays_blocked():
    bridge = PhoneBridge()
    await _register_fake_node(bridge, takeover_reason="请在主屏完成指纹验证")

    with pytest.raises(PhoneNodeError, match="正在等待用户主屏接管"):
        await bridge.perform_action("pixel-9", {"action": "back", "display": "background"})

    summary, snap = await bridge.perform_action("pixel-9", {"action": "back", "display": "foreground"})
    assert summary == "ok"
    assert snap is not None and snap.display_target == "foreground"

    # 前台动作返回后，后台接管门禁依然有效
    with pytest.raises(PhoneNodeError, match="正在等待用户主屏接管"):
        await bridge.perform_action("pixel-9", {"action": "back", "display": "background"})


@pytest.mark.asyncio
async def test_steps_and_wait_for_lock_initial_auto_display_target():
    bridge = PhoneBridge()
    call_count = 0

    def on_request(req_id, op, payload, session):
        nonlocal call_count
        call_count += 1
        disp = payload.get("display")
        # 第 1 步跑在后台后，模拟助手离线切到 accessibility_only；
        # 后续 wait_for 轮询和第 2 步必须继续锁定 background，绝不能漂移到 foreground！
        if call_count == 1:
            bridge.handle_incoming(
                session,
                {
                    "type": "state",
                    "display_mode": "accessibility_only",
                    "default_display_target": "foreground",
                },
            )
            return {
                "type": "response",
                "request_id": req_id,
                "ok": True,
                "result": {
                    "message": "step1",
                    "screen": {
                        "snapshot_ref": req_id,
                        "display_id": 3,
                        "display_target": "background",
                        "width": 1008,
                        "height": 2244,
                        "rotation": 0,
                        "package_name": "com.android.settings",
                        "activity_name": ".Settings",
                        "pip_state": "running",
                        "audio_muted": False,
                        "nodes": [{"ref": 1, "role": "text", "name": "加载中", "bounds": [0, 0, 10, 10]}],
                    },
                },
            }
        if op == "observe":
            assert disp == "background"
            return {
                "type": "response",
                "request_id": req_id,
                "ok": True,
                "result": {
                    "snapshot_ref": req_id,
                    "display_id": 3,
                    "display_target": "background",
                    "width": 1008,
                    "height": 2244,
                    "rotation": 0,
                    "package_name": "com.android.settings",
                    "activity_name": ".Settings",
                    "pip_state": "running",
                    "audio_muted": False,
                    "nodes": [{"ref": 2, "role": "button", "name": "已就绪", "clickable": True, "bounds": [0, 0, 10, 10]}],
                },
            }
        assert disp == "background"
        return {
            "type": "response",
            "request_id": req_id,
            "ok": False,
            "error": "后台显示器未就绪，未接管主屏",
        }

    _, sent = await _register_fake_node(bridge, display_mode="virtual_display", on_request=on_request)

    class _NoopControl(PhoneControl):
        async def _record_started(self, key, control_binding, identity):
            return None

        async def _ensure_owner(self, identity):
            return None

    control = _NoopControl(None, bridge)
    outcome = await control.action(
        "k1",
        "binding-1",
        {
            "display": "auto",
            "steps": [
                {"action": "back", "wait_for": "已就绪"},
                {"action": "tap", "target": "已就绪"},
            ],
            "_phone": {"session_id": "s1", "source": "chat", "turn_input_id": "in-1"},
        },
    )
    assert [req["payload"]["display"] for req in sent] == ["background", "background", "background"]
    assert outcome.error is not None and "后台显示器未就绪" in outcome.error


@pytest.mark.asyncio
async def test_phone_devices_tool_displays_foreground_and_screen_status():
    bridge = PhoneBridge()
    await _register_fake_node(
        bridge,
        device_id="pixel-9",
        display_mode="virtual_display",
        default_display_target="background",
        main_screen_interactive=True,
        main_screen_locked=False,
        main_foreground_package="com.tencent.mm",
    )
    await _register_fake_node(
        bridge,
        device_id="pixel-unknown-lock",
        display_mode="accessibility_only",
        virtual_display_id=None,
        default_display_target="foreground",
        main_screen_interactive=True,
        main_screen_locked=None,
        main_foreground_package="",
    )
    tool = PhoneDevicesTool(bridge)
    res = await tool.invoke("k1", {})
    text = res.parts[0].value
    assert "default_target=background" in text
    assert "foreground_allowed=true" in text
    assert "main_screen=on/unlocked (com.tencent.mm)" in text
    assert "main_screen=on" in text
    assert "pixel-unknown-lock" in text and "on/unlocked ()" not in text


def test_input_models_and_wire_payload_display():
    obs = PhoneObserveInput.model_validate({"display": "foreground"})
    assert obs.display == "foreground"
    act = PhoneActionInput.model_validate({"description": "返回桌面", "action": "press_key", "key_code": "HOME", "display": "foreground"})
    assert act.display == "foreground"
    with pytest.raises(ValidationError):
        PhoneObserveInput.model_validate({"display": "invalid"})

    p_auto = wire_payload({"action": "back"}, last=True, include_screenshot=False, display="auto")
    assert "display" not in p_auto
    p_fg = wire_payload({"action": "back"}, last=True, include_screenshot=False, display="foreground")
    assert p_fg["display"] == "foreground"
