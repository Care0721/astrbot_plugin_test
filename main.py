"""在线测试 —— 让用户随时确认 Bot 是否在线，并给出可读的运行诊断。

指令：
    /测试       基础在线确认（别名：ping、在线、在线测试、存活）
    /测试状态   详细运行诊断（别名：体检、自检）
    /测试统计   使用统计（别名：测试数据）
    /测试帮助   指令与占位符说明（别名：测试指令）

LLM 工具：
    check_bot_online  让大模型在对话中主动确认 Bot 在线状态
"""

from __future__ import annotations

import math
import time
import traceback
from pathlib import Path
from typing import Any

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star

from .core.config import PluginSettings
from .core.diagnostics import (
    RuntimeInfo,
    collect_runtime_info,
    format_latency,
    format_memory,
    format_uptime,
    message_latency_ms,
)
from .core.stats import StatsSnapshot, StatsStore
from .core.templates import render_template, safe_strftime

PLUGIN_VERSION = "2.0.0"
PLUGIN_DIR_NAME = "astrbot_plugin_test"
_MAX_COOLDOWN_ENTRIES = 2000

HELP_TEXT = (
    "在线测试 · 指令说明\n"
    "──────────────\n"
    "/测试       确认 Bot 在线，返回时间、运行时长与延迟\n"
    "/测试状态   查看版本、资源占用、平台等详细诊断\n"
    "/测试统计   查看累计次数、独立用户与高频用户\n"
    "/测试帮助   显示本说明\n"
    "──────────────\n"
    "模板占位符：{time} {uptime} {latency} {cost} {user} {platform} "
    "{version} {total} {today} {users} {last}\n"
    "详细诊断额外支持：{astrbot} {python} {memory} {threads} {os} "
    "{host} {process_uptime} {top}"
)


class BotOnlineTestPlugin(Star):
    """在线测试插件：确认 Bot 存活状态并提供运行时诊断。

    面向「Bot 到底还活着吗」这一高频疑问，提供轻量、可配置、可统计的
    自检能力。所有输出模板均可通过 WebUI 配置，统计写入 AstrBot 数据目录，
    不使用任何第三方网络请求。
    """

    def __init__(self, context: Context, config: AstrBotConfig | None = None) -> None:
        super().__init__(context)
        self.config = config or {}
        self._settings = PluginSettings.from_config(self.config)
        self._started_at = time.monotonic()
        self._cooldowns: dict[str, float] = {}
        self._stats = StatsStore(
            max_users=self._settings.max_tracked_users,
            kv_get=getattr(self, "get_kv_data", None),
            kv_put=getattr(self, "put_kv_data", None),
            file_path=self._stats_file_path(),
        )
        logger.info(
            "[在线测试] 插件已加载 v%s，统计存储：%s",
            PLUGIN_VERSION,
            self._stats.storage_backend,
        )

    # ------------------------------------------------------------------ 指令

    @filter.command("测试", alias={"ping", "在线", "在线测试", "存活"})
    async def test_online(self, event: AstrMessageEvent):
        """确认 Bot 是否在线，返回当前时间、运行时长与消息延迟。"""
        started = time.perf_counter()
        try:
            await self._stats.ensure_loaded()
            remaining = self._cooldown_remaining(event)
            if remaining > 0:
                yield event.plain_result(
                    f"操作过于频繁，请 {math.ceil(remaining)} 秒后再试。"
                )
                return

            info = collect_runtime_info(self._started_at)
            latency = message_latency_ms(event)
            snapshot = self._record_check(event)
            await self._stats.flush()

            text = render_template(
                self._settings.reply_template,
                self._build_values(event, info, snapshot, latency, started),
                self._settings.dropped_placeholders,
            )
            yield event.plain_result(text)
            logger.info(
                "[在线测试] %s(%s) 触发，延迟 %s",
                event.get_sender_name(),
                event.get_sender_id(),
                format_latency(latency),
            )
        except Exception:
            logger.error("[在线测试] 执行失败：\n%s", traceback.format_exc())
            yield event.plain_result("在线测试执行失败，请查看 AstrBot 日志。")

    @filter.command("测试状态", alias={"体检", "自检"})
    async def test_detail(self, event: AstrMessageEvent):
        """查看详细运行诊断：版本、资源占用、平台与统计。"""
        started = time.perf_counter()
        try:
            if self._settings.admin_only_detail and not event.is_admin():
                yield event.plain_result("该指令仅管理员可用。")
                return

            await self._stats.ensure_loaded()
            info = collect_runtime_info(self._started_at)
            latency = message_latency_ms(event)
            snapshot = self._stats.snapshot()

            text = render_template(
                self._settings.detail_template,
                self._build_values(event, info, snapshot, latency, started),
                self._settings.dropped_placeholders,
            )
            yield event.plain_result(text)
        except Exception:
            logger.error("[在线测试] 诊断执行失败：\n%s", traceback.format_exc())
            yield event.plain_result("诊断执行失败，请查看 AstrBot 日志。")

    @filter.command("测试统计", alias={"测试数据"})
    async def test_stats(self, event: AstrMessageEvent):
        """查看在线测试的累计次数、独立用户与高频用户。"""
        started = time.perf_counter()
        try:
            await self._stats.ensure_loaded()
            info = collect_runtime_info(self._started_at)
            snapshot = self._stats.snapshot()
            text = render_template(
                self._settings.stats_template,
                self._build_values(event, info, snapshot, None, started),
                self._settings.dropped_placeholders,
            )
            yield event.plain_result(text)
        except Exception:
            logger.error("[在线测试] 统计执行失败：\n%s", traceback.format_exc())
            yield event.plain_result("统计读取失败，请查看 AstrBot 日志。")

    @filter.command("测试帮助", alias={"测试指令"})
    async def test_help(self, event: AstrMessageEvent):
        """显示在线测试插件的指令与模板占位符说明。"""
        yield event.plain_result(HELP_TEXT)

    # -------------------------------------------------------------- LLM 工具

    @filter.llm_tool(name="check_bot_online")
    async def check_bot_online(self, event: AstrMessageEvent) -> str:
        """检查 AstrBot 当前是否在线，并返回运行时长与消息延迟。

        当用户询问「你还在吗」「Bot 是否掉线」时调用此工具。
        """
        try:
            await self._stats.ensure_loaded()
            info = collect_runtime_info(self._started_at)
            latency = message_latency_ms(event)
            snapshot = self._record_check(event)
            await self._stats.flush()
            return (
                f"Bot 在线。插件版本 {PLUGIN_VERSION}，"
                f"已运行 {format_uptime(info.plugin_uptime)}，"
                f"消息延迟 {format_latency(latency)}，"
                f"累计测试 {snapshot.total} 次。"
            )
        except Exception:
            logger.error("[在线测试] LLM 工具执行失败：\n%s", traceback.format_exc())
            return "在线状态检查失败，请查看 AstrBot 日志。"

    # ---------------------------------------------------------------- 生命周期

    @filter.on_astrbot_loaded()
    async def on_astrbot_loaded(self):
        """AstrBot 启动完成后预热统计数据，便于首条指令立即返回。"""
        try:
            await self._stats.ensure_loaded()
            logger.info(
                "[在线测试] 就绪，历史统计已加载（%s）", self._stats.storage_backend
            )
        except Exception:
            logger.error("[在线测试] 预加载统计失败：\n%s", traceback.format_exc())

    async def terminate(self):
        """插件卸载/停用时强制落盘统计，避免数据丢失。"""
        try:
            await self._stats.flush(force=True)
        except Exception:
            logger.error("[在线测试] 退出时保存统计失败：\n%s", traceback.format_exc())

    # ------------------------------------------------------------------ 内部

    def _build_values(
        self,
        event: AstrMessageEvent,
        info: RuntimeInfo,
        snapshot: StatsSnapshot,
        latency_ms: float | None,
        started: float,
    ) -> dict[str, Any]:
        """组装模板占位符取值。"""
        return {
            "time": safe_strftime(self._settings.time_format),
            "uptime": format_uptime(info.plugin_uptime),
            "process_uptime": format_uptime(info.process_uptime),
            "latency": format_latency(latency_ms),
            "cost": f"{(time.perf_counter() - started) * 1000:.1f} ms",
            "user": event.get_sender_name() or "未知用户",
            "platform": event.get_platform_name() or "未知平台",
            "version": PLUGIN_VERSION,
            "astrbot": info.astrbot_version,
            "python": info.python_version,
            "memory": format_memory(info.memory_mb),
            "threads": info.threads if info.threads is not None else "未知",
            "os": info.os_name,
            "host": info.hostname,
            "total": snapshot.total,
            "today": snapshot.today,
            "users": snapshot.users,
            "last": self._format_last(snapshot),
            "top": self._format_top(snapshot),
        }

    def _format_last(self, snapshot: StatsSnapshot) -> str:
        if snapshot.last_at is None:
            return "暂无记录"
        moment = safe_strftime(self._settings.time_format, snapshot.last_at)
        return f"{moment} · {snapshot.last_name or '未知用户'}"

    def _format_top(self, snapshot: StatsSnapshot) -> str:
        if not snapshot.top:
            return "暂无记录"
        lines = [
            f"  {index}. {name} — {count} 次"
            for index, (name, count) in enumerate(snapshot.top, start=1)
        ]
        return "\n".join(lines)

    def _record_check(self, event: AstrMessageEvent) -> StatsSnapshot:
        """记录一次成功测试并返回最新快照。"""
        self._stats.record(event.get_sender_id(), event.get_sender_name())
        return self._stats.snapshot()

    def _cooldown_remaining(self, event: AstrMessageEvent) -> float:
        """返回当前用户剩余冷却秒数，管理员不受限制。"""
        cooldown = self._settings.cooldown_seconds
        if cooldown <= 0:
            return 0.0
        try:
            if event.is_admin():
                return 0.0
        except Exception:
            pass

        user_id = str(event.get_sender_id() or "unknown")
        now = time.monotonic()
        last_used = self._cooldowns.get(user_id)
        remaining = 0.0 if last_used is None else cooldown - (now - last_used)
        if remaining > 0:
            return remaining

        self._cooldowns[user_id] = now
        if len(self._cooldowns) > _MAX_COOLDOWN_ENTRIES:
            self._prune_cooldowns(now, cooldown)
        return 0.0

    def _prune_cooldowns(self, now: float, cooldown: float) -> None:
        """清理已过期记录，避免长期运行后字典无限增长。"""
        expired = [
            user_id
            for user_id, last_used in self._cooldowns.items()
            if now - last_used > cooldown
        ]
        for user_id in expired:
            self._cooldowns.pop(user_id, None)

    def _stats_file_path(self) -> Path:
        """统计降级存储路径：AstrBot data 目录下的 plugin_data。"""
        try:
            from astrbot.core.utils.astrbot_path import get_astrbot_data_path

            data_path = Path(get_astrbot_data_path())
        except Exception:
            data_path = Path.cwd() / "data"
        return data_path / "plugin_data" / PLUGIN_DIR_NAME / "stats.json"
