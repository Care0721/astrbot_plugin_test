"""为单元测试构造最小可用的 AstrBot 运行时替身。

真实的 AstrBot 运行时依赖大量第三方包，插件单元测试只需要
``astrbot.api`` 暴露的少量符号。这里按 AstrBot 4.30 的公开接口签名
构造替身，使 ``main.py`` 能以 ``data.plugins.<name>.main`` 的真实
模块路径被导入，从而验证相对导入是否可用。
"""

from __future__ import annotations

import sys
import time
import types
from typing import Any


class FakeResult:
    """模拟 MessageEventResult，只保留测试关心的文本。"""

    def __init__(self, text: str) -> None:
        self.text = text

    def __repr__(self) -> str:
        return f"FakeResult({self.text!r})"


class FakeSender:
    """模拟 AstrBotMessage.sender。"""

    def __init__(self, user_id: str = "", nickname: str | None = "") -> None:
        self.user_id = user_id
        self.nickname = nickname


class FakeMessageObject:
    """模拟 AstrBotMessage，只提供 timestamp / sender / group_id。"""

    def __init__(
        self,
        timestamp: float | None = None,
        sender: FakeSender | None = None,
        group_id: str = "",
    ) -> None:
        self.timestamp = int(time.time() if timestamp is None else timestamp)
        self.sender = sender or FakeSender()
        self.group_id = group_id


class FakeEvent:
    """模拟 AstrMessageEvent 中插件实际使用到的方法。

    与真实实现一致：``get_sender_id`` / ``get_sender_name`` 都从
    ``message_obj.sender`` 读取，因此可以构造 QQ 官方机器人那种
    昵称或 ID 缺失的事件。
    """

    def __init__(
        self,
        *,
        user_id: str = "10001",
        sender_name: str | None = "真纺",
        platform: str = "aiocqhttp",
        admin: bool = False,
        latency_seconds: float = 0.8,
        group_id: str = "",
    ) -> None:
        self.message_obj = FakeMessageObject(
            time.time() - latency_seconds,
            FakeSender(user_id=user_id, nickname=sender_name),
            group_id=group_id,
        )
        self.message_str = "测试"
        self.unified_msg_origin = f"{platform}:FriendMessage:{user_id}"
        self._platform = platform
        self._admin = admin

    def get_sender_id(self) -> str:
        sender = getattr(self.message_obj, "sender", None)
        user_id = getattr(sender, "user_id", None)
        return user_id if isinstance(user_id, str) else ""

    def get_sender_name(self) -> str:
        sender = getattr(self.message_obj, "sender", None)
        nickname = getattr(sender, "nickname", None)
        if nickname is None:
            return ""
        return nickname if isinstance(nickname, str) else str(nickname)

    def get_platform_name(self) -> str:
        return self._platform

    def get_session_id(self) -> str:
        return f"session-{self.get_sender_id() or 'x'}"

    def get_group_id(self) -> str:
        return getattr(self.message_obj, "group_id", "")

    def is_private_chat(self) -> bool:
        return not self.get_group_id()

    def is_admin(self) -> bool:
        return self._admin

    def plain_result(self, text: str) -> FakeResult:
        return FakeResult(text)


class FakeStar:
    """模拟 Star 基类，包含 AstrBot 的插件 KV 存储接口。"""

    kv_store: dict[str, dict[str, Any]] = {}
    kv_should_fail = False
    plugin_id = "care/astrbot_plugin_test"

    def __init__(self, context: Any = None, config: Any = None) -> None:
        self.context = context

    async def put_kv_data(self, key: str, value: Any) -> None:
        if FakeStar.kv_should_fail:
            raise RuntimeError("kv store unavailable")
        FakeStar.kv_store.setdefault(self.plugin_id, {})[key] = value

    async def get_kv_data(self, key: str, default: Any = None) -> Any:
        if FakeStar.kv_should_fail:
            raise RuntimeError("kv store unavailable")
        return FakeStar.kv_store.get(self.plugin_id, {}).get(key, default)

    async def delete_kv_data(self, key: str) -> None:
        FakeStar.kv_store.get(self.plugin_id, {}).pop(key, None)


class _FilterProxy:
    """模拟 astrbot.api.event.filter，记录注册结果供断言使用。"""

    def __init__(self) -> None:
        self.commands: dict[str, dict[str, Any]] = {}
        self.llm_tools: dict[str, Any] = {}
        self.hooks: list[str] = []

    def command(self, name: str, alias: set[str] | None = None, **_kwargs: Any):
        def decorator(func):
            self.commands[name] = {"alias": alias or set(), "handler": func}
            return func

        return decorator

    def llm_tool(self, name: str | None = None, **_kwargs: Any):
        def decorator(func):
            self.llm_tools[name or func.__name__] = func
            return func

        return decorator

    def on_astrbot_loaded(self, **_kwargs: Any):
        def decorator(func):
            self.hooks.append("on_astrbot_loaded")
            return func

        return decorator


class FakeConfig(dict):
    """模拟 AstrBotConfig（dict 子类）。"""


class FakeLogger:
    """收集日志，避免测试输出污染。"""

    def __init__(self) -> None:
        self.records: list[tuple[str, tuple[Any, ...]]] = []

    def _record(self, level: str):
        def handler(message: Any, *args: Any, **_kwargs: Any) -> None:
            self.records.append((level, (message, *args)))

        return handler

    def info(self, message: Any, *args: Any, **kwargs: Any) -> None:
        self._record("info")(message, *args, **kwargs)

    def warning(self, message: Any, *args: Any, **kwargs: Any) -> None:
        self._record("warning")(message, *args, **kwargs)

    def error(self, message: Any, *args: Any, **kwargs: Any) -> None:
        self._record("error")(message, *args, **kwargs)

    def debug(self, message: Any, *args: Any, **kwargs: Any) -> None:
        self._record("debug")(message, *args, **kwargs)


class FakeWebRequest:
    """模拟 astrbot.api.web.request 代理，仅保留 json() 读取。"""

    def __init__(self) -> None:
        self.payload: dict[str, Any] = {}

    async def json(self, default: Any = None) -> Any:
        if self.payload is None:
            return {} if default is None else default
        return self.payload


class FakeContext:
    """模拟 Star Context，记录插件注册的 Web API。"""

    def __init__(self) -> None:
        self.web_apis: list[tuple[str, Any, list[str], str]] = []

    def register_web_api(
        self, route: str, handler: Any, methods: list[str], desc: str
    ) -> None:
        self.web_apis.append((route, handler, methods, desc))


def install(data_path: str) -> dict[str, Any]:
    """把替身模块注册进 sys.modules，返回测试需要的句柄。"""
    filter_proxy = _FilterProxy()
    logger_proxy = FakeLogger()
    web_request = FakeWebRequest()

    astrbot = types.ModuleType("astrbot")
    astrbot.__version__ = "4.30.0"

    api = types.ModuleType("astrbot.api")
    api.AstrBotConfig = FakeConfig
    api.logger = logger_proxy
    api.sp = object()

    api_event = types.ModuleType("astrbot.api.event")
    api_event.AstrMessageEvent = FakeEvent
    api_event.filter = filter_proxy

    api_star = types.ModuleType("astrbot.api.star")
    api_star.Context = FakeContext
    api_star.Star = FakeStar
    api_star.register = lambda *a, **k: lambda cls: cls

    api_web = types.ModuleType("astrbot.api.web")
    api_web.request = web_request
    api_web.json_response = lambda payload, status_code=200: payload
    api_web.error_response = lambda message, status_code=400: {
        "ok": False,
        "error": message,
        "status": status_code,
    }

    core = types.ModuleType("astrbot.core")
    core_utils = types.ModuleType("astrbot.core.utils")
    astrbot_path = types.ModuleType("astrbot.core.utils.astrbot_path")
    astrbot_path.get_astrbot_data_path = lambda: data_path
    astrbot_path.get_astrbot_root = lambda: data_path

    api.__path__ = []  # type: ignore[attr-defined]
    astrbot.__path__ = []  # type: ignore[attr-defined]

    modules = {
        "astrbot": astrbot,
        "astrbot.api": api,
        "astrbot.api.event": api_event,
        "astrbot.api.star": api_star,
        "astrbot.api.web": api_web,
        "astrbot.core": core,
        "astrbot.core.utils": core_utils,
        "astrbot.core.utils.astrbot_path": astrbot_path,
    }
    sys.modules.update(modules)
    return {
        "filter": filter_proxy,
        "logger": logger_proxy,
        "modules": modules,
        "web_request": web_request,
        "context_cls": FakeContext,
    }
