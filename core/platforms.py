"""平台适配层。

插件需要在不同适配器上表现一致。OneBot v11（``aiocqhttp``）与
QQ 官方机器人（``qq_official`` / ``qq_official_webhook``）在以下方面存在差异：

- 平台名称：适配器 ``name`` 不同，直接展示英文 ID 对用户不友好。
- 发送者昵称：QQ 官方机器人部分事件（如频道私信、匿名消息）不提供昵称，
  ``get_sender_name()`` 会返回空字符串。
- 发送者 ID：极少数事件中 ``sender.user_id`` 不是字符串，``get_sender_id()``
  会返回空字符串，需要回退到会话 ID。
- 管理员判定：QQ 官方机器人通常不填充 ``event.role``，``is_admin()`` 恒为
  ``False``，因此需要配置项中的管理员白名单作为补充。

本模块集中处理这些差异，避免在指令逻辑里散落平台判断。
"""

from __future__ import annotations

from typing import Any

UNKNOWN = "未知"

PLATFORM_LABELS: dict[str, str] = {
    "aiocqhttp": "OneBot v11",
    "qq_official": "QQ 官方机器人",
    "qq_official_webhook": "QQ 官方机器人（Webhook）",
    "telegram": "Telegram",
    "wecom": "企业微信",
    "wecom_ai_bot": "企业微信智能机器人",
    "lark": "飞书",
    "dingtalk": "钉钉",
    "discord": "Discord",
    "slack": "Slack",
    "kook": "KOOK",
    "vocechat": "VoceChat",
    "weixin_official_account": "微信公众号",
    "weixin_oc": "微信开放平台",
    "satori": "Satori",
    "misskey": "Misskey",
    "line": "LINE",
    "matrix": "Matrix",
    "mattermost": "Mattermost",
}

CHAT_TYPE_GROUP = "群聊"
CHAT_TYPE_PRIVATE = "私聊"


def platform_id(event: Any) -> str:
    """返回适配器 ID，例如 ``aiocqhttp``、``qq_official``。"""
    try:
        name = event.get_platform_name()
    except Exception:
        return UNKNOWN
    text = str(name or "").strip()
    return text or UNKNOWN


def platform_label(event: Any) -> str:
    """返回适合展示的平台名称，未知平台回退为原始 ID。"""
    raw = platform_id(event)
    return PLATFORM_LABELS.get(raw, raw)


def chat_type(event: Any) -> str:
    """判断会话类型：群聊或私聊。"""
    try:
        return CHAT_TYPE_PRIVATE if event.is_private_chat() else CHAT_TYPE_GROUP
    except Exception:
        pass
    try:
        return CHAT_TYPE_GROUP if event.get_group_id() else CHAT_TYPE_PRIVATE
    except Exception:
        return UNKNOWN


def sender_identity(event: Any) -> tuple[str, str]:
    """返回 ``(用户 ID, 展示昵称)``，对缺失字段做回退。

    QQ 官方机器人不保证昵称与 ID 存在，因此这里依次尝试：
    适配器接口 → ``message_obj.sender.nickname`` → 会话 ID → 占位文本。
    """
    raw_id = ""
    try:
        raw_id = str(event.get_sender_id() or "").strip()
    except Exception:
        raw_id = ""

    name = ""
    try:
        name = str(event.get_sender_name() or "").strip()
    except Exception:
        name = ""
    if not name:
        sender = getattr(getattr(event, "message_obj", None), "sender", None)
        nickname = getattr(sender, "nickname", None)
        if isinstance(nickname, str):
            name = nickname.strip()
        elif nickname is not None:
            name = str(nickname).strip()

    if not raw_id:
        try:
            raw_id = str(event.get_session_id() or "").strip()
        except Exception:
            raw_id = ""

    if not name:
        suffix = raw_id[-4:] if raw_id else ""
        name = f"用户{suffix}" if suffix else "未知用户"

    return (raw_id or "unknown")[:64], name[:24]


def is_admin(event: Any, admin_ids: frozenset[str] | set[str] | None = None) -> bool:
    """判定管理员：白名单优先，其次适配器提供的角色信息。

    QQ 官方机器人一般不填充 ``role``，此时只能依赖 ``admin_user_ids`` 配置。
    """
    user_id, _ = sender_identity(event)
    if admin_ids and user_id in admin_ids:
        return True
    try:
        return bool(event.is_admin())
    except Exception:
        return False
