"""使用统计存储。

优先写入 AstrBot 的插件 KV 存储（``Star.put_kv_data``），
不可用时自动降级到 ``data/plugin_data/<plugin>/stats.json``，
保证任何部署形态下统计都不会因为存储异常而导致指令失败。
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

KV_KEY = "stats"
_SCHEMA_VERSION = 1
_FLUSH_INTERVAL_SECONDS = 5.0
_KEEP_DAYS = 30
_MAX_NAME_LENGTH = 24
_MAX_RECENT = 20


@dataclass(slots=True)
class StatsSnapshot:
    """统计快照，用于模板渲染。"""

    total: int = 0
    today: int = 0
    users: int = 0
    last_at: float | None = None
    last_name: str | None = None
    top: list[tuple[str, int]] = field(default_factory=list)


class StatsStore:
    """线程/协程安全的轻量统计存储。"""

    def __init__(
        self,
        *,
        max_users: int = 200,
        kv_get: Callable[[str], Awaitable[Any]] | None = None,
        kv_put: Callable[[str, Any], Awaitable[None]] | None = None,
        file_path: Path | None = None,
    ) -> None:
        self._max_users = max(1, int(max_users))
        self._kv_get = kv_get
        self._kv_put = kv_put
        self._file_path = file_path
        self._kv_available = kv_get is not None and kv_put is not None
        self._data: dict[str, Any] = _empty_data()
        self._loaded = False
        self._dirty = False
        self._last_flush = 0.0
        self._lock = asyncio.Lock()

    @property
    def storage_backend(self) -> str:
        """当前使用的存储后端，便于日志排查。"""
        return "kv" if self._kv_available else "file"

    async def ensure_loaded(self) -> None:
        """惰性加载历史数据，重复调用只生效一次。"""
        if self._loaded:
            return
        async with self._lock:
            if self._loaded:
                return
            if self._kv_available:
                loaded = await self._load_from_kv()
                if loaded is None:
                    loaded = await asyncio.to_thread(self._load_from_file)
            else:
                loaded = await asyncio.to_thread(self._load_from_file)
            if loaded:
                self._data = _normalize(loaded)
            self._loaded = True

    def record(
        self,
        user_id: str,
        user_name: str,
        timestamp: float | None = None,
        platform: str | None = None,
    ) -> None:
        """记录一次成功的在线测试。

        Args:
            user_id: 发送者 ID。
            user_name: 展示昵称。
            timestamp: 记录时间，默认当前时间。
            platform: 平台展示名，用于最近记录列表。
        """
        now = time.time() if timestamp is None else float(timestamp)
        user_key = _clean_key(user_id)
        display_name = _clean_name(user_name, user_key)
        platform_name = _clean_name(platform, "未知平台")
        day_key = time.strftime("%Y-%m-%d", time.localtime(now))

        self._data["total"] = int(self._data.get("total", 0)) + 1
        days = self._data.setdefault("days", {})
        days[day_key] = int(days.get(day_key, 0)) + 1
        users = self._data.setdefault("users", {})
        entry = users.get(user_key) or {"n": 0, "t": 0.0, "name": display_name}
        entry["n"] = int(entry.get("n", 0)) + 1
        entry["t"] = now
        entry["name"] = display_name
        users[user_key] = entry
        self._data["last"] = {"id": user_key, "name": display_name, "t": now}

        recent = self._data.setdefault("recent", [])
        recent.insert(
            0,
            {
                "t": now,
                "name": display_name,
                "uid": user_key,
                "p": platform_name,
            },
        )
        del recent[_MAX_RECENT:]

        self._prune(day_key)
        self._dirty = True

    async def flush(self, *, force: bool = False) -> None:
        """把内存数据落盘，默认按最小间隔节流。"""
        if not self._dirty and not force:
            return
        now = time.monotonic()
        if not force and now - self._last_flush < _FLUSH_INTERVAL_SECONDS:
            return
        async with self._lock:
            snapshot = json.loads(json.dumps(self._data))
            self._dirty = False
            self._last_flush = now
        if self._kv_available:
            try:
                await self._kv_put(KV_KEY, snapshot)  # type: ignore[misc]
                return
            except Exception:
                self._kv_available = False
        await asyncio.to_thread(self._write_file, snapshot)

    def snapshot(self, timestamp: float | None = None) -> StatsSnapshot:
        """生成当前统计快照。"""
        now = time.time() if timestamp is None else float(timestamp)
        day_key = time.strftime("%Y-%m-%d", time.localtime(now))
        users = self._data.get("users", {})
        last = self._data.get("last") or {}
        ranked = sorted(
            (
                (str(item.get("name") or key), int(item.get("n", 0)))
                for key, item in users.items()
                if isinstance(item, dict)
            ),
            key=lambda pair: pair[1],
            reverse=True,
        )
        return StatsSnapshot(
            total=int(self._data.get("total", 0)),
            today=int(self._data.get("days", {}).get(day_key, 0)),
            users=len(users),
            last_at=float(last["t"])
            if isinstance(last, dict) and "t" in last
            else None,
            last_name=str(last.get("name"))
            if isinstance(last, dict) and last.get("name")
            else None,
            top=ranked[:5],
        )

    def recent_checks(self) -> list[dict[str, Any]]:
        """返回最近记录（最新在前），供 WebUI 面板展示。"""
        recent = self._data.get("recent")
        if not isinstance(recent, list):
            return []
        items: list[dict[str, Any]] = []
        for entry in recent[:_MAX_RECENT]:
            if not isinstance(entry, dict):
                continue
            timestamp = _safe_float(entry.get("t"))
            items.append(
                {
                    "t": timestamp or 0.0,
                    "name": _clean_name(entry.get("name"), ""),
                    "uid": _clean_key(entry.get("uid", "")),
                    "platform": _clean_name(entry.get("p"), "未知平台"),
                }
            )
        return items

    async def reset(self) -> None:
        """清空全部统计并立即落盘。"""
        async with self._lock:
            self._data = _empty_data()
            self._loaded = True
            self._dirty = True
        await self.flush(force=True)

    async def _load_from_kv(self) -> dict[str, Any] | None:
        try:
            payload = await self._kv_get(KV_KEY)  # type: ignore[misc]
        except Exception:
            self._kv_available = False
            return None
        return payload if isinstance(payload, dict) else None

    def _load_from_file(self) -> dict[str, Any] | None:
        path = self._file_path
        if path is None or not path.exists():
            return None
        try:
            with path.open(encoding="utf-8") as handle:
                payload = json.load(handle)
        except (OSError, ValueError):
            return None
        return payload if isinstance(payload, dict) else None

    def _write_file(self, payload: dict[str, Any]) -> None:
        path = self._file_path
        if path is None:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temp_path = path.with_suffix(path.suffix + ".tmp")
            with temp_path.open("w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)
            os.replace(temp_path, path)
        except OSError:
            return

    def _prune(self, current_day: str) -> None:
        """裁剪历史日期与用户表，避免数据无限增长。"""
        days = self._data.get("days")
        if isinstance(days, dict):
            days.setdefault(current_day, 0)
            if len(days) > _KEEP_DAYS:
                ordered = sorted(days.items(), key=lambda pair: pair[0], reverse=True)
                self._data["days"] = dict(ordered[:_KEEP_DAYS])
        users = self._data.get("users")
        if isinstance(users, dict) and len(users) > self._max_users:
            ordered_users = sorted(
                users.items(),
                key=lambda pair: (
                    float(pair[1].get("t", 0.0)) if isinstance(pair[1], dict) else 0.0
                ),
                reverse=True,
            )
            self._data["users"] = dict(ordered_users[: self._max_users])


def _empty_data() -> dict[str, Any]:
    return {
        "v": _SCHEMA_VERSION,
        "total": 0,
        "days": {},
        "users": {},
        "last": None,
        "recent": [],
    }


def _normalize(payload: dict[str, Any]) -> dict[str, Any]:
    """把外部数据收敛为内部结构，容忍旧版本或损坏数据。"""
    data = _empty_data()
    try:
        data["total"] = max(0, int(payload.get("total", 0)))
    except (TypeError, ValueError):
        data["total"] = 0
    raw_days = payload.get("days")
    if isinstance(raw_days, dict):
        days: dict[str, int] = {}
        for key, value in raw_days.items():
            parsed = _safe_int(value)
            if parsed is not None:
                days[str(key)] = parsed
        data["days"] = days
    raw_users = payload.get("users")
    if isinstance(raw_users, dict):
        users: dict[str, Any] = {}
        for key, value in raw_users.items():
            if not isinstance(value, dict):
                continue
            users[str(key)] = {
                "n": _safe_int(value.get("n")) or 0,
                "t": _safe_float(value.get("t")) or 0.0,
                "name": _clean_name(value.get("name"), str(key)),
            }
        data["users"] = users
    raw_last = payload.get("last")
    if isinstance(raw_last, dict):
        last_timestamp = _safe_float(raw_last.get("t"))
        if last_timestamp is not None:
            data["last"] = {
                "id": _clean_key(raw_last.get("id", "")),
                "name": _clean_name(raw_last.get("name"), ""),
                "t": last_timestamp,
            }
    raw_recent = payload.get("recent")
    if isinstance(raw_recent, list):
        recent: list[dict[str, Any]] = []
        for entry in raw_recent:
            if not isinstance(entry, dict):
                continue
            entry_timestamp = _safe_float(entry.get("t"))
            if entry_timestamp is None:
                continue
            recent.append(
                {
                    "t": entry_timestamp,
                    "name": _clean_name(entry.get("name"), ""),
                    "uid": _clean_key(entry.get("uid", "")),
                    "p": _clean_name(entry.get("p"), "未知平台"),
                }
            )
            if len(recent) >= _MAX_RECENT:
                break
        data["recent"] = recent
    return data


def _safe_int(value: object) -> int | None:
    try:
        return max(0, int(value))  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        return None


def _safe_float(value: object) -> float | None:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def _clean_key(value: object) -> str:
    text = str(value or "unknown").strip()
    return text[:64] or "unknown"


def _clean_name(value: object, fallback: str) -> str:
    text = str(value or "").replace("\n", " ").replace("\r", " ").strip()
    if not text:
        text = fallback or "未知用户"
    return text[:_MAX_NAME_LENGTH]
