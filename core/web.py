"""WebUI 面板依赖的安全封装。

``astrbot.api.web`` 在部分旧版本中不存在（或尚未提供 ``request`` 代理）。
这里做一次性探测并给出等价降级实现，使插件在低版本上仍能加载，
只是 WebUI 面板接口不可用。
"""

from __future__ import annotations

from typing import Any

try:  # pragma: no cover - 取决于运行环境
    from astrbot.api.web import error_response, json_response, request

    AVAILABLE = True
except Exception:  # pragma: no cover - 旧版本 AstrBot
    AVAILABLE = False
    request = None  # type: ignore[assignment]

    def json_response(payload: Any, status_code: int = 200) -> Any:
        """降级实现：直接返回可被序列化的字典。"""
        return payload

    def error_response(message: str, status_code: int = 400) -> Any:
        """降级实现：返回带错误信息的字典。"""
        return {"ok": False, "error": message, "status": status_code}


async def read_json_body(default: dict[str, Any] | None = None) -> dict[str, Any]:
    """安全读取请求 JSON，任何异常都返回默认值。"""
    fallback: dict[str, Any] = dict(default or {})
    if request is None:
        return fallback
    try:
        payload = await request.json(default=fallback)
    except Exception:
        return fallback
    return payload if isinstance(payload, dict) else fallback
