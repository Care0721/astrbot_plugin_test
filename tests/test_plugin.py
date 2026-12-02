"""插件单元测试。

运行方式（仓库根目录）：
    python -m unittest discover -s tests -v

测试会把插件目录复制到临时 ``data/plugins/`` 结构下，并按 AstrBot 的真实
模块路径 ``data.plugins.astrbot_plugin_test.main`` 导入，因此同时验证了
插件目录布局与相对导入是否可用。
"""

from __future__ import annotations

import asyncio
import importlib
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PLUGIN_NAME = "astrbot_plugin_test"
MODULE_PATH = f"data.plugins.{PLUGIN_NAME}.main"

sys.path.insert(0, str(REPO_ROOT))

from tests import fake_astrbot  # noqa: E402


def _bootstrap() -> tuple[object, dict]:
    temp_root = tempfile.mkdtemp(prefix="astrbot_plugin_test_")
    plugin_dir = Path(temp_root) / "data" / "plugins" / PLUGIN_NAME
    plugin_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(
        REPO_ROOT,
        plugin_dir,
        ignore=shutil.ignore_patterns(
            ".git",
            "tests",
            "__pycache__",
            "*.pyc",
            "logo.png",
            ".gitignore",
        ),
    )
    sys.path.insert(0, temp_root)
    handles = fake_astrbot.install(str(Path(temp_root) / "data"))
    module = importlib.import_module(MODULE_PATH)
    return module, {
        **handles,
        "temp_root": temp_root,
        "data_path": Path(temp_root) / "data",
    }


_STATE: tuple[object, dict] | None = None


def _state() -> tuple[object, dict]:
    """整个测试进程只初始化一次，避免模块缓存导致装饰器注册丢失。"""
    global _STATE
    if _STATE is None:
        _STATE = _bootstrap()
    return _STATE


class PluginTestBase(unittest.TestCase):
    """共享的插件模块与辅助方法。"""

    module: object
    handles: dict

    @classmethod
    def setUpClass(cls) -> None:
        cls.module, cls.handles = _state()

    def setUp(self) -> None:
        fake_astrbot.FakeStar.kv_store.clear()
        fake_astrbot.FakeStar.kv_should_fail = False
        self.handles["logger"].records.clear()
        stats_dir = self.handles["data_path"] / "plugin_data" / PLUGIN_NAME
        if stats_dir.exists():
            shutil.rmtree(stats_dir)

    # ------------------------------------------------------------- 辅助方法

    def make_plugin(self, context=None, **config):
        self.context = self.handles["context_cls"]() if context is None else context
        return self.module.BotOnlineTestPlugin(context=self.context, config=config)

    def run_command(self, plugin, handler_name: str, event) -> str:
        handler = getattr(plugin, handler_name)

        async def _collect() -> str:
            chunks = []
            async for result in handler(event):
                chunks.append(result.text)
            return "\n".join(chunks)

        return asyncio.run(_collect())

    def stats_file(self) -> Path:
        return self.handles["data_path"] / "plugin_data" / PLUGIN_NAME / "stats.json"


class MetadataTest(PluginTestBase):
    """元数据与注册信息是否符合 AstrBot 插件规范。"""

    def test_metadata_required_fields(self):
        raw = (REPO_ROOT / "metadata.yaml").read_text(encoding="utf-8")
        for field in ("name", "desc", "version", "author", "repo"):
            self.assertRegex(raw, rf"(?m)^{field}:\s*\S+")

    def test_version_matches_metadata(self):
        raw = (REPO_ROOT / "metadata.yaml").read_text(encoding="utf-8")
        version = re.search(r"(?m)^version:\s*(\S+)", raw).group(1)
        self.assertEqual(version, self.module.PLUGIN_VERSION)

    def test_changelog_covers_current_version(self):
        changelog = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn(self.module.PLUGIN_VERSION, changelog)

    def test_config_schema_matches_settings(self):
        schema = json.loads(
            (REPO_ROOT / "_conf_schema.json").read_text(encoding="utf-8")
        )
        settings = self.module.PluginSettings()
        for field in settings.__slots__:
            self.assertIn(
                field, schema, f"配置项 {field} 未在 _conf_schema.json 中声明"
            )

    def test_commands_registered(self):
        commands = self.handles["filter"].commands
        self.assertEqual(
            set(commands),
            {"测试", "测试状态", "测试统计", "测试帮助"},
        )
        self.assertEqual(
            commands["测试"]["alias"], {"ping", "在线", "在线测试", "存活"}
        )

    def test_llm_tool_registered(self):
        self.assertIn("check_bot_online", self.handles["filter"].llm_tools)


class TemplateTest(PluginTestBase):
    """模板渲染必须永不抛异常。"""

    def test_unknown_placeholder_is_preserved(self):
        text = self.module.render_template(
            "延迟 {latency} / 未知 {oops}", {"latency": "1 ms"}
        )
        self.assertIn("1 ms", text)
        self.assertIn("{oops}", text)

    def test_disabled_placeholder_hides_whole_line(self):
        template = "第一行\n消息延迟：{latency}\n第三行"
        text = self.module.render_template(template, {"latency": "1 ms"}, {"latency"})
        self.assertEqual(text, "第一行\n第三行")

    def test_unbalanced_braces_do_not_raise(self):
        text = self.module.render_template("时间 {time} {{ 未闭合", {"time": "12:00"})
        self.assertIn("12:00", text)

    def test_trailing_whitespace_trimmed(self):
        self.assertEqual(self.module.render_template("a   \nb\t\n", {}), "a\nb")


class SettingsTest(PluginTestBase):
    """配置收敛：任何脏数据都要退化为可用配置。"""

    def test_defaults_for_empty_config(self):
        settings = self.module.PluginSettings.from_config({})
        self.assertEqual(settings.cooldown_seconds, 3.0)
        self.assertTrue(settings.show_latency)
        self.assertEqual(settings.time_format, "%Y-%m-%d %H:%M:%S")

    def test_dirty_values_are_coerced(self):
        settings = self.module.PluginSettings.from_config(
            {
                "cooldown_seconds": "-8",
                "show_latency": "false",
                "show_uptime": 0,
                "max_tracked_users": "999999",
                "time_format": "",
                "reply_template": "   ",
            }
        )
        self.assertEqual(settings.cooldown_seconds, 0.0)
        self.assertFalse(settings.show_latency)
        self.assertFalse(settings.show_uptime)
        self.assertEqual(settings.max_tracked_users, 10000)
        self.assertEqual(settings.time_format, "%Y-%m-%d %H:%M:%S")
        self.assertEqual(
            settings.reply_template, self.module.PluginSettings().reply_template
        )

    def test_dropped_placeholders(self):
        settings = self.module.PluginSettings(show_latency=False, show_uptime=False)
        self.assertEqual(
            settings.dropped_placeholders, {"latency", "uptime", "process_uptime"}
        )


class DiagnosticsTest(PluginTestBase):
    """运行诊断的格式化逻辑。"""

    def test_format_uptime_ranges(self):
        format_uptime = self.module.format_uptime
        self.assertEqual(format_uptime(None), "未知")
        self.assertEqual(format_uptime(0.4), "不足 1 秒")
        self.assertEqual(format_uptime(8), "8 秒")
        self.assertEqual(format_uptime(75), "1 分 15 秒")
        self.assertEqual(format_uptime(3725), "1 小时 2 分 5 秒")
        self.assertEqual(format_uptime(90061), "1 天 1 小时 1 分 1 秒")

    def test_format_latency_guards_abnormal_values(self):
        format_latency = self.module.format_latency
        self.assertEqual(format_latency(None), "未知")
        self.assertEqual(format_latency(-5), "未知")
        self.assertEqual(format_latency(999_999), "未知")
        self.assertEqual(format_latency(12), "12 ms")
        self.assertEqual(format_latency(2500), "2.50 s")


class OnlineCommandTest(PluginTestBase):
    """/测试 的核心行为。"""

    def test_returns_online_confirmation(self):
        plugin = self.make_plugin()
        text = self.run_command(plugin, "test_online", fake_astrbot.FakeEvent())
        self.assertIn("Bot 在线状态确认", text)
        self.assertIn("当前时间：", text)
        self.assertIn("运行时长：", text)
        self.assertIn("消息延迟：", text)

    def test_latency_can_be_hidden(self):
        plugin = self.make_plugin(show_latency=False, show_uptime=False)
        text = self.run_command(plugin, "test_online", fake_astrbot.FakeEvent())
        self.assertNotIn("消息延迟", text)
        self.assertNotIn("运行时长", text)

    def test_cooldown_blocks_second_call(self):
        plugin = self.make_plugin(cooldown_seconds=30)
        event = fake_astrbot.FakeEvent()
        self.run_command(plugin, "test_online", event)
        text = self.run_command(plugin, "test_online", fake_astrbot.FakeEvent())
        self.assertIn("操作过于频繁", text)

    def test_admin_bypasses_cooldown(self):
        plugin = self.make_plugin(cooldown_seconds=30)
        for _ in range(2):
            text = self.run_command(
                plugin, "test_online", fake_astrbot.FakeEvent(admin=True)
            )
            self.assertIn("Bot 在线状态确认", text)

    def test_broken_template_falls_back_to_plain_text(self):
        plugin = self.make_plugin(reply_template="坏了 {unknown} {")
        text = self.run_command(plugin, "test_online", fake_astrbot.FakeEvent())
        self.assertIn("坏了", text)


class DetailAndStatsTest(PluginTestBase):
    """/测试状态 与 /测试统计。"""

    def test_detail_contains_runtime_info(self):
        plugin = self.make_plugin()
        text = self.run_command(plugin, "test_detail", fake_astrbot.FakeEvent())
        self.assertIn("Bot 运行诊断", text)
        self.assertIn("Python：", text)
        self.assertIn("AstrBot：", text)
        self.assertIn("消息平台：OneBot v11", text)
        self.assertIn("适配器 ID：aiocqhttp", text)
        self.assertIn("会话类型：私聊", text)

    def test_detail_can_be_admin_only(self):
        plugin = self.make_plugin(admin_only_detail=True)
        denied = self.run_command(plugin, "test_detail", fake_astrbot.FakeEvent())
        self.assertIn("仅管理员可用", denied)
        allowed = self.run_command(
            plugin, "test_detail", fake_astrbot.FakeEvent(admin=True)
        )
        self.assertIn("Bot 运行诊断", allowed)

    def test_stats_accumulate_per_user(self):
        plugin = self.make_plugin(cooldown_seconds=0)
        self.run_command(
            plugin, "test_online", fake_astrbot.FakeEvent(user_id="1", sender_name="甲")
        )
        self.run_command(
            plugin, "test_online", fake_astrbot.FakeEvent(user_id="2", sender_name="乙")
        )
        text = self.run_command(plugin, "test_stats", fake_astrbot.FakeEvent())
        self.assertIn("累计测试：2 次", text)
        self.assertIn("独立用户：2", text)
        self.assertIn("甲", text)

    def test_help_lists_all_commands(self):
        plugin = self.make_plugin()
        text = self.run_command(plugin, "test_help", fake_astrbot.FakeEvent())
        for command in ("/测试", "/测试状态", "/测试统计", "/测试帮助"):
            self.assertIn(command, text)


class LlmToolTest(PluginTestBase):
    """LLM 工具返回可读文本。"""

    def test_check_bot_online(self):
        plugin = self.make_plugin()
        result = asyncio.run(plugin.check_bot_online(fake_astrbot.FakeEvent()))
        self.assertIsInstance(result, str)
        self.assertIn("Bot 在线", result)


class PersistenceTest(PluginTestBase):
    """统计持久化：KV 优先，失败时降级到文件。"""

    def test_stats_survive_new_instance_via_kv(self):
        first = self.make_plugin(cooldown_seconds=0)
        self.run_command(first, "test_online", fake_astrbot.FakeEvent())
        second = self.make_plugin(cooldown_seconds=0)
        text = self.run_command(second, "test_stats", fake_astrbot.FakeEvent())
        self.assertIn("累计测试：1 次", text)

    def test_kv_failure_falls_back_to_file(self):
        fake_astrbot.FakeStar.kv_should_fail = True
        if self.stats_file().exists():
            self.stats_file().unlink()
        plugin = self.make_plugin(cooldown_seconds=0)
        self.run_command(plugin, "test_online", fake_astrbot.FakeEvent())
        self.assertTrue(self.stats_file().exists(), "KV 不可用时应写入本地文件")
        payload = json.loads(self.stats_file().read_text(encoding="utf-8"))
        self.assertEqual(payload["total"], 1)
        fake_astrbot.FakeStar.kv_should_fail = False

    def test_corrupted_stats_file_is_tolerated(self):
        fake_astrbot.FakeStar.kv_should_fail = True
        self.stats_file().parent.mkdir(parents=True, exist_ok=True)
        self.stats_file().write_text("{not json", encoding="utf-8")
        plugin = self.make_plugin(cooldown_seconds=0)
        text = self.run_command(plugin, "test_stats", fake_astrbot.FakeEvent())
        self.assertIn("累计测试：0 次", text)
        fake_astrbot.FakeStar.kv_should_fail = False


class PlatformCompatTest(PluginTestBase):
    """OneBot v11 与 QQ 官方机器人的差异处理。"""

    def test_platform_labels(self):
        module = self.module
        onebot = fake_astrbot.FakeEvent(platform="aiocqhttp")
        qq = fake_astrbot.FakeEvent(platform="qq_official")
        qq_hook = fake_astrbot.FakeEvent(platform="qq_official_webhook")
        unknown = fake_astrbot.FakeEvent(platform="some_new_adapter")
        self.assertEqual(module.platform_label(onebot), "OneBot v11")
        self.assertEqual(module.platform_id(onebot), "aiocqhttp")
        self.assertEqual(module.platform_label(qq), "QQ 官方机器人")
        self.assertEqual(module.platform_label(qq_hook), "QQ 官方机器人（Webhook）")
        self.assertEqual(module.platform_label(unknown), "some_new_adapter")

    def test_chat_type_detection(self):
        private = fake_astrbot.FakeEvent()
        group = fake_astrbot.FakeEvent(group_id="g-1")
        self.assertEqual(self.module.chat_type(private), "私聊")
        self.assertEqual(self.module.chat_type(group), "群聊")

    def test_qq_official_missing_nickname_falls_back(self):
        event = fake_astrbot.FakeEvent(
            user_id="9F2C1A77", sender_name=None, platform="qq_official"
        )
        user_id, name = self.module.sender_identity(event)
        self.assertEqual(user_id, "9F2C1A77")
        self.assertEqual(name, "用户1A77")

    def test_missing_sender_id_falls_back_to_session(self):
        event = fake_astrbot.FakeEvent(user_id="", sender_name="")
        user_id, name = self.module.sender_identity(event)
        self.assertTrue(user_id.startswith("session-"))
        self.assertTrue(name)

    def test_qq_official_reply_renders_platform(self):
        plugin = self.make_plugin(cooldown_seconds=0)
        event = fake_astrbot.FakeEvent(
            platform="qq_official", sender_name=None, group_id="g-1"
        )
        detail = self.run_command(plugin, "test_detail", event)
        self.assertIn("消息平台：QQ 官方机器人", detail)
        self.assertIn("适配器 ID：qq_official", detail)
        self.assertIn("会话类型：群聊", detail)

    def test_admin_allowlist_bypasses_cooldown_on_qq_official(self):
        plugin = self.make_plugin(cooldown_seconds=30, admin_user_ids="123456, 7788")
        event = fake_astrbot.FakeEvent(
            user_id="123456", platform="qq_official", admin=False
        )
        for _ in range(2):
            text = self.run_command(plugin, "test_online", event)
            self.assertIn("Bot 在线状态确认", text)

    def test_admin_allowlist_unlocks_admin_only_detail(self):
        plugin = self.make_plugin(admin_only_detail=True, admin_user_ids="123456\n7788")
        allowed = self.run_command(
            plugin,
            "test_detail",
            fake_astrbot.FakeEvent(user_id="7788", platform="qq_official"),
        )
        self.assertIn("Bot 运行诊断", allowed)
        denied = self.run_command(
            plugin,
            "test_detail",
            fake_astrbot.FakeEvent(user_id="999", platform="qq_official"),
        )
        self.assertIn("仅管理员可用", denied)

    def test_admin_ids_parsing(self):
        settings = self.module.PluginSettings.from_config(
            {"admin_user_ids": "111，222;333 444  111"}
        )
        self.assertEqual(settings.admin_user_ids, ("111", "222", "333", "444"))


class WebPanelTest(PluginTestBase):
    """WebUI 面板的后端接口。"""

    def test_web_api_registered(self):
        self.make_plugin()
        routes = [item[0] for item in self.context.web_apis]
        self.assertIn("/astrbot_plugin_test/overview", routes)
        self.assertIn("/astrbot_plugin_test/stats/reset", routes)
        methods = {item[0]: item[2] for item in self.context.web_apis}
        self.assertEqual(methods["/astrbot_plugin_test/overview"], ["GET"])
        self.assertEqual(methods["/astrbot_plugin_test/stats/reset"], ["POST"])

    def test_overview_payload(self):
        plugin = self.make_plugin(cooldown_seconds=0)
        self.run_command(plugin, "test_online", fake_astrbot.FakeEvent())
        payload = asyncio.run(plugin.page_overview())
        self.assertEqual(payload["plugin"]["version"], self.module.PLUGIN_VERSION)
        self.assertEqual(payload["stats"]["total"], 1)
        self.assertEqual(payload["stats"]["users"], 1)
        self.assertEqual(payload["top"][0]["count"], 1)
        self.assertEqual(len(payload["recent"]), 1)
        self.assertEqual(payload["recent"][0]["platform"], "OneBot v11")
        self.assertIn("plugin_uptime_text", payload["runtime"])
        self.assertIn("admin_count", payload["settings"])

    def test_overview_works_without_web_support(self):
        plugin = self.make_plugin(context=object())
        payload = asyncio.run(plugin.page_overview())
        self.assertEqual(payload["stats"]["total"], 0)

    def test_reset_requires_confirmation(self):
        plugin = self.make_plugin(cooldown_seconds=0)
        self.run_command(plugin, "test_online", fake_astrbot.FakeEvent())
        self.handles["web_request"].payload = {}
        result = asyncio.run(plugin.page_reset_stats())
        self.assertFalse(result.get("ok", True))
        self.assertEqual(asyncio.run(plugin.page_overview())["stats"]["total"], 1)

    def test_reset_clears_stats(self):
        plugin = self.make_plugin(cooldown_seconds=0)
        self.run_command(plugin, "test_online", fake_astrbot.FakeEvent())
        self.handles["web_request"].payload = {"confirm": True}
        result = asyncio.run(plugin.page_reset_stats())
        self.assertTrue(result["ok"])
        payload = asyncio.run(plugin.page_overview())
        self.assertEqual(payload["stats"]["total"], 0)
        self.assertEqual(payload["recent"], [])


class RecentChecksTest(PluginTestBase):
    """最近记录列表的容量与顺序。"""

    def test_recent_is_newest_first_and_capped(self):
        store = self.module.StatsStore(max_users=10, file_path=self.stats_file())
        asyncio.run(store.ensure_loaded())
        for index in range(25):
            store.record(
                str(index),
                f"用户{index}",
                timestamp=1000 + index,
                platform="OneBot v11",
            )
        recent = store.recent_checks()
        self.assertEqual(len(recent), 20)
        self.assertEqual(recent[0]["name"], "用户24")
        self.assertEqual(recent[-1]["name"], "用户5")
        self.assertEqual(recent[0]["platform"], "OneBot v11")


if __name__ == "__main__":
    unittest.main()
