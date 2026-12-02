/**
 * 在线测试 · 运行状态面板
 *
 * 数据来自插件 Web API：
 *   GET  overview      -> 运行状态 + 统计 + 最近记录
 *   POST stats/reset   -> 清空统计（需 confirm: true）
 *
 * 所有用户昵称都以 textContent 渲染，避免统计里出现 HTML 注入。
 */

const bridge = window.AstrBotPluginView;
const REFRESH_MS = 15000;

const el = (id) => document.getElementById(id);

const TEXT_KEYS = {
  title: ["views.overview.title", "运行状态"],
  subtitle: [
    "views.overview.subtitle",
    "实时查看在线测试插件的运行情况与使用统计",
  ],
  auto: ["views.overview.auto_refresh", "自动刷新"],
  refresh: ["views.overview.refresh", "刷新"],
  statusLoading: ["views.overview.status_loading", "连接中"],
  statusOk: ["views.overview.status_ok", "运行中"],
  statusError: ["views.overview.status_error", "读取失败"],
  total: ["views.overview.total", "累计测试"],
  today: ["views.overview.today", "今日测试"],
  users: ["views.overview.users", "独立用户"],
  uptime: ["views.overview.uptime", "运行时长"],
  hintTotal: ["views.overview.hint_total", "自插件启用以来"],
  hintToday: ["views.overview.hint_today", "按本地日期统计"],
  hintUsers: ["views.overview.hint_users", "去重后的测试用户"],
  hintUptime: ["views.overview.hint_uptime", "插件实例加载至今"],
  runtime: ["views.overview.runtime", "运行环境"],
  top: ["views.overview.top", "高频用户"],
  recent: ["views.overview.recent", "最近记录"],
  thTime: ["views.overview.th_time", "时间"],
  thUser: ["views.overview.th_user", "用户"],
  thPlatform: ["views.overview.th_platform", "平台"],
  dangerTitle: ["views.overview.danger_title", "清空统计"],
  dangerDesc: [
    "views.overview.danger_desc",
    "删除全部累计次数、用户与最近记录，不可恢复。插件运行状态不受影响。",
  ],
  reset: ["views.overview.reset", "清空统计"],
  resetArmed: ["views.overview.reset_armed", "再次点击确认"],
  resetDone: ["views.overview.reset_done", "已清空"],
  empty: ["views.overview.empty", "暂无记录"],
  rtVersion: ["views.overview.rt_version", "插件版本"],
  rtAstrbot: ["views.overview.rt_astrbot", "AstrBot"],
  rtPython: ["views.overview.rt_python", "Python"],
  rtProcess: ["views.overview.rt_process", "进程运行时长"],
  rtMemory: ["views.overview.rt_memory", "内存占用"],
  rtThreads: ["views.overview.rt_threads", "线程数"],
  rtOs: ["views.overview.rt_os", "操作系统"],
  rtHost: ["views.overview.rt_host", "主机名"],
  chipCooldown: ["views.overview.chip_cooldown", "冷却"],
  chipStorage: ["views.overview.chip_storage", "存储"],
  chipAdmins: ["views.overview.chip_admins", "管理员白名单"],
  chipDetail: ["views.overview.chip_detail", "诊断权限"],
  detailAdmin: ["views.overview.detail_admin", "仅管理员"],
  detailAll: ["views.overview.detail_all", "所有人"],
  unitSeconds: ["views.overview.unit_seconds", "秒"],
  unitTimes: ["views.overview.unit_times", "次"],
  unitPeople: ["views.overview.unit_people", "人"],
  footStorage: ["views.overview.foot_storage", "存储后端"],
};

let latest = null;
let timer = null;
let loading = false;

function t(key, fallback) {
  if (!bridge || typeof bridge.t !== "function") {
    return fallback;
  }
  const value = bridge.t(key, fallback);
  return typeof value === "string" && value.trim() ? value : fallback;
}

function locale() {
  if (!bridge || typeof bridge.getLocale !== "function") {
    return "zh-CN";
  }
  return bridge.getLocale() || "zh-CN";
}

function formatNumber(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) {
    return "–";
  }
  try {
    return new Intl.NumberFormat(locale()).format(number);
  } catch {
    return String(number);
  }
}

function applyStaticText() {
  const pairs = [
    ["title", TEXT_KEYS.title],
    ["subtitle", TEXT_KEYS.subtitle],
    ["auto-label", TEXT_KEYS.auto],
    ["refresh", TEXT_KEYS.refresh],
    ["label-total", TEXT_KEYS.total],
    ["label-today", TEXT_KEYS.today],
    ["label-users", TEXT_KEYS.users],
    ["label-uptime", TEXT_KEYS.uptime],
    ["hint-total", TEXT_KEYS.hintTotal],
    ["hint-today", TEXT_KEYS.hintToday],
    ["hint-users", TEXT_KEYS.hintUsers],
    ["hint-uptime", TEXT_KEYS.hintUptime],
    ["title-runtime", TEXT_KEYS.runtime],
    ["title-top", TEXT_KEYS.top],
    ["title-recent", TEXT_KEYS.recent],
    ["th-time", TEXT_KEYS.thTime],
    ["th-user", TEXT_KEYS.thUser],
    ["th-platform", TEXT_KEYS.thPlatform],
    ["title-danger", TEXT_KEYS.dangerTitle],
    ["danger-desc", TEXT_KEYS.dangerDesc],
  ];
  for (const [id, [key, fallback]] of pairs) {
    const node = el(id);
    if (node) {
      node.textContent = t(key, fallback);
    }
  }
  const labels = [
    ["rt-version", TEXT_KEYS.rtVersion],
    ["rt-astrbot", TEXT_KEYS.rtAstrbot],
    ["rt-python", TEXT_KEYS.rtPython],
    ["rt-process", TEXT_KEYS.rtProcess],
    ["rt-memory", TEXT_KEYS.rtMemory],
    ["rt-threads", TEXT_KEYS.rtThreads],
    ["rt-os", TEXT_KEYS.rtOs],
    ["rt-host", TEXT_KEYS.rtHost],
  ];
  for (const [id, [key, fallback]] of labels) {
    const node = el(id);
    const dt = node?.previousElementSibling;
    if (dt) {
      dt.textContent = t(key, fallback);
    }
  }
  document.title = `${t(...TEXT_KEYS.title)} · AstrBot`;
}

function setStatus(state, text) {
  const pill = el("status");
  if (pill) {
    pill.dataset.state = state;
  }
  const label = el("status-text");
  if (label) {
    label.textContent = text;
  }
}

function setValue(id, value) {
  const node = el(id);
  if (node) {
    node.textContent = value;
  }
}

function render(data) {
  latest = data;
  const runtime = data.runtime || {};
  const stats = data.stats || {};

  setValue("stat-total", formatNumber(stats.total));
  setValue("stat-today", formatNumber(stats.today));
  setValue("stat-users", formatNumber(stats.users));
  setValue("stat-uptime", runtime.plugin_uptime_text || "–");

  setValue("rt-version", data.plugin?.version || "–");
  setValue("rt-astrbot", runtime.astrbot || "–");
  setValue("rt-python", runtime.python || "–");
  setValue("rt-process", runtime.process_uptime_text || "–");
  setValue("rt-memory", runtime.memory_text || "–");
  setValue(
    "rt-threads",
    runtime.threads === null || runtime.threads === undefined
      ? "–"
      : String(runtime.threads),
  );
  setValue("rt-os", runtime.os || "–");
  setValue("rt-host", runtime.host || "–");

  renderTop(data.top || []);
  renderRecent(data.recent || []);
  renderChips(data);

  setValue("foot-time", data.generated_at_text || "–");
  setValue("foot-storage", data.plugin?.storage || "–");
}

function renderTop(items) {
  const list = el("top-list");
  if (!list) {
    return;
  }
  list.replaceChildren();
  if (!items.length) {
    const li = document.createElement("li");
    li.className = "empty";
    li.textContent = t(...TEXT_KEYS.empty);
    list.appendChild(li);
    return;
  }
  items.forEach((item, index) => {
    const li = document.createElement("li");

    const rank = document.createElement("span");
    rank.className = "rank";
    rank.textContent = String(index + 1);

    const name = document.createElement("span");
    name.className = "name";
    name.textContent = item.name;

    const count = document.createElement("span");
    count.className = "count";
    count.textContent = `${formatNumber(item.count)} ${t(...TEXT_KEYS.unitTimes)}`;

    li.append(rank, name, count);
    list.appendChild(li);
  });
}

function renderRecent(items) {
  const body = el("recent-body");
  if (!body) {
    return;
  }
  body.replaceChildren();
  setValue(
    "recent-count",
    items.length ? `${formatNumber(items.length)}` : "",
  );
  if (!items.length) {
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.colSpan = 3;
    cell.className = "empty";
    cell.textContent = t(...TEXT_KEYS.empty);
    row.appendChild(cell);
    body.appendChild(row);
    return;
  }
  for (const item of items) {
    const row = document.createElement("tr");

    const timeCell = document.createElement("td");
    timeCell.textContent = item.time || "–";

    const nameCell = document.createElement("td");
    nameCell.textContent = item.name || "–";

    const platformCell = document.createElement("td");
    platformCell.className = "muted";
    platformCell.textContent = item.platform || "–";

    row.append(timeCell, nameCell, platformCell);
    body.appendChild(row);
  }
}

function renderChips(data) {
  const wrap = el("settings-chips");
  if (!wrap) {
    return;
  }
  wrap.replaceChildren();
  const settings = data.settings || {};
  const chips = [
    [
      TEXT_KEYS.chipCooldown,
      `${formatNumber(settings.cooldown_seconds)} ${t(...TEXT_KEYS.unitSeconds)}`,
    ],
    [TEXT_KEYS.chipStorage, data.plugin?.storage || "–"],
    [
      TEXT_KEYS.chipAdmins,
      `${formatNumber(settings.admin_count)} ${t(...TEXT_KEYS.unitPeople)}`,
    ],
    [
      TEXT_KEYS.chipDetail,
      settings.admin_only_detail
        ? t(...TEXT_KEYS.detailAdmin)
        : t(...TEXT_KEYS.detailAll),
    ],
  ];
  for (const [[key, fallback], value] of chips) {
    const chip = document.createElement("span");
    chip.className = "chip";
    chip.append(document.createTextNode(`${t(key, fallback)} `));
    const strong = document.createElement("b");
    strong.textContent = value;
    chip.appendChild(strong);
    wrap.appendChild(chip);
  }
}

async function load({ silent = false } = {}) {
  if (!bridge || typeof bridge.apiGet !== "function") {
    setStatus("error", t(...TEXT_KEYS.statusError));
    return;
  }
  if (loading) {
    return;
  }
  loading = true;
  if (!silent) {
    setStatus("loading", t(...TEXT_KEYS.statusLoading));
  }
  try {
    const data = await bridge.apiGet("overview");
    if (!data || typeof data !== "object" || data.error) {
      throw new Error(data?.error || "empty response");
    }
    render(data);
    setStatus("ok", t(...TEXT_KEYS.statusOk));
  } catch (error) {
    console.error("[online-test] 读取面板数据失败", error);
    setStatus("error", t(...TEXT_KEYS.statusError));
  } finally {
    loading = false;
  }
}

function schedule() {
  if (timer) {
    clearInterval(timer);
    timer = null;
  }
  if (!el("auto-refresh")?.checked) {
    return;
  }
  timer = setInterval(() => {
    if (!document.hidden) {
      load({ silent: true });
    }
  }, REFRESH_MS);
}

function setupReset() {
  const button = el("reset");
  if (!button) {
    return;
  }
  let armed = false;
  let armTimer = null;

  const disarm = () => {
    armed = false;
    button.classList.remove("armed");
    button.textContent = t(...TEXT_KEYS.reset);
    if (armTimer) {
      clearTimeout(armTimer);
      armTimer = null;
    }
  };

  button.addEventListener("click", async () => {
    if (!armed) {
      armed = true;
      button.classList.add("armed");
      button.textContent = t(...TEXT_KEYS.resetArmed);
      armTimer = setTimeout(disarm, 4000);
      return;
    }
    disarm();
    button.disabled = true;
    try {
      await bridge.apiPost("stats/reset", { confirm: true });
      button.textContent = t(...TEXT_KEYS.resetDone);
      await load();
      setTimeout(() => {
        button.textContent = t(...TEXT_KEYS.reset);
      }, 1600);
    } catch (error) {
      console.error("[online-test] 清空统计失败", error);
      setStatus("error", t(...TEXT_KEYS.statusError));
    } finally {
      button.disabled = false;
    }
  });
}

async function main() {
  applyStaticText();
  setupReset();

  el("refresh")?.addEventListener("click", () => load());
  el("auto-refresh")?.addEventListener("change", schedule);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) {
      load({ silent: true });
    }
  });

  if (!bridge) {
    setStatus("error", t(...TEXT_KEYS.statusError));
    return;
  }

  try {
    await bridge.ready();
  } catch (error) {
    console.error("[online-test] Bridge 初始化失败", error);
  }

  applyStaticText();
  bridge.onContext(() => {
    applyStaticText();
    if (latest) {
      render(latest);
    }
  });

  await load();
  schedule();
}

main();
