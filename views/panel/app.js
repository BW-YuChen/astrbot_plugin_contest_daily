/*
 * 竞赛日报 · 「推送测试」面板前端（1.3.0 起，1.6.0 增「名言库」「缓存维护」）
 *
 * 运行在 Dashboard 的受限 iframe 里，只能通过 window.AstrBotPluginView 这个 bridge
 * 和宿主通信（拿不到 cookies / localStorage / 父页面 DOM）。后端接口在 main.py 里用
 * context.register_web_api() 注册，endpoint 是**相对插件**的，不带插件名前缀：
 *
 *   apiGet("status")                                             运行状态 + 目标会话 + 提醒计划 + 名言库 + 缓存
 *   apiPost("push-test",   {scope,targets})                      只给勾选的会话推日报测试
 *   apiPost("remind-test", {scope,targets,contestId})            只给勾选的会话推赛前提醒测试
 *   apiPost("alias",       {umo, alias})                         给会话绑自定义备注
 *   apiPost("reset-sent",  {})                                   把当天「已推送」清零
 *   apiPost("clear-cache", {kind:"cf"|"nk"|"problemset"|"all"})  清战绩查询缓存
 *   apiPost("quote",       {action, id?, text?, by?})            名言库增/删/屏蔽/恢复
 *   apiPost("notice",      {action:"save", items:[{text,start,end}]})  附加通知整表保存
 *   apiPost("keyword",     {action:"save"|"toggle"|"test", ...})   关键词回复：整表保存 / 开关 / 预演
 *                                （start/end 是日历选出来的 YYYY-MM-DD，空 = 该端不限）
 *
 * 勾选状态**默认全空**：用户要求「测试要选择推送的群，以免打扰」。
 * 所以没勾任何会话时两个测试按钮是禁用的，绝不会悄悄退化成「全群开推」。
 *
 * 名言库区（1.6.0）：用户要求「名言库支持可视化管理，我要看到全部名言」——
 * 所以这里把**每一条**都渲染出来（含被屏蔽的，只是显示为灰色 + 标「已屏蔽」），
 * 并支持按分类 / 关键词 / 只看已屏蔽 三种筛选。屏蔽与新增都写服务端，成功后直接用
 * 接口返回的整份名言库重渲染（不再多发一次 status 请求）。
 *
 * 降级考虑：bridge 还没注入（或页面被直接打开）时不要抛异常，给出可读提示即可 ——
 * 插件本体和 /推送测试、/提醒测试 指令都不受影响。
 */

const bridge = window.AstrBotPluginView || window.AstrBotPluginPage || null;

const $ = (id) => document.getElementById(id);
const els = {
  time: $("c-time"),
  subs: $("c-subs"),
  sent: $("c-sent"),
  cacheCard: $("c-cache"),   // 顶部状态卡「赛程缓存」
  cacheBox: $("cache"),      // ⑤ 缓存维护区的容器（别和上面那张卡混了）
  hint: $("hint-line"),
  banner: $("banner"),
  sessions: $("sessions"),
  sessionsTitle: $("sessions-title"),
  targets: $("targets"),
  targetsHint: $("targets-hint"),
  plan: $("plan"),
  planHint: $("plan-hint"),
  btnPush: $("btn-push"),
  btnRemind: $("btn-remind"),
  btnReset: $("btn-reset"),
  btnRefresh: $("btn-refresh"),
  btnAll: $("btn-all"),
  btnNone: $("btn-none"),
  btnUnread: $("btn-unread"),
  // 名言库
  quotes: $("quotes"),
  quotesHint: $("quotes-hint"),
  quoteCat: $("quote-cat"),
  quoteSearch: $("quote-search"),
  quoteNewText: $("quote-new-text"),
  quoteNewBy: $("quote-new-by"),
  btnQuoteAdd: $("btn-quote-add"),
  btnQuoteReset: $("btn-quote-reset"),
  btnOnlyBlocked: $("btn-only-blocked"),
  quoteBanner: $("quote-banner"),
  // 缓存维护
  cacheHint: $("cache-hint"),
  cacheBanner: $("cache-banner"),
  // 附加通知（1.8.10）
  notices: $("notices"),
  noticeHint: $("notice-hint"),
  noticeBanner: $("notice-banner"),
  noticePreview: $("notice-preview"),
  noticePreviewTitle: $("notice-preview-title"),
  noticeDirty: $("notice-dirty"),
  btnNoticeAdd: $("btn-notice-add"),
  btnNoticeReload: $("btn-notice-reload"),
  btnNoticeSave: $("btn-notice-save"),
  // 关键词回复（1.9.0）
  keywords: $("keywords"),
  kwHint: $("keyword-hint"),
  kwBanner: $("kw-banner"),
  kwStatus: $("kw-status"),
  kwPlatformHint: $("kw-platform-hint"),
  kwDirty: $("kw-dirty"),
  kwEnabled: $("kw-enabled"),
  kwGate: $("kw-gate"),
  kwGateHint: $("kw-gate-hint"),
  btnKwAdd: $("btn-kw-add"),
  btnKwReload: $("btn-kw-reload"),
  btnKwSave: $("btn-kw-save"),
  btnKwTest: $("btn-kw-test"),
  kwTestInput: $("kw-test-input"),
  kwTestOut: $("kw-test-out"),
  // 语义兜底（1.9.3）
  kwLlm: $("kw-llm"),
  kwLlmReview: $("kw-llm-review"),
  kwLlmHint: $("kw-llm-hint"),
  kwLlmProvider: $("kw-llm-provider"),
  kwLlmKeyLink: $("kw-llm-keylink"),
  kwLlmBase: $("kw-llm-base"),
  kwLlmModel: $("kw-llm-model"),
  kwLlmModels: $("kw-llm-models"),
  kwLlmTimeout: $("kw-llm-timeout"),
  kwLlmKey: $("kw-llm-key"),
  btnKwLlmModels: $("btn-kw-llm-models"),
  btnKwLlmClear: $("btn-kw-llm-clear"),
  btnKwLlmSave: $("btn-kw-llm-save"),
  btnKwLlmTest: $("btn-kw-llm-test"),
  kwLlmTestInput: $("kw-llm-test-input"),
  kwLlmOut: $("kw-llm-out"),
  kwLlmLog: $("kw-llm-log"),
};

/** 面板的本地状态：会话清单、勾选集合、提醒计划、本轮选中的比赛、名言库、缓存 */
const state = {
  targets: [],
  selected: new Set(),
  reminders: [],
  plan: {},
  picked: "",
  quotes: { items: [], stats: {}, cats: [], truncated: false, enabledCats: [] },
  qFilter: { cat: "", kw: "", onlyBlocked: false },
  cacheStats: {},
  // 附加通知：serverNotices 是服务器上那份（用来算「改没改」），draft 是正在编辑的
  notices: { items: [], today: "", divider: "---", preview: "", maxLen: 300, maxItems: 20 },
  noticeDraft: [],
  keywords: {
    enabled: false, paused: false, cooldown: 30, items: [], problems: [],
    wordGate: true, segmenter: {},
    llm: {
      enabled: false, ready: false, why: "", baseUrl: "", model: "", keyMask: "",
      timeout: 8, provider: "custom", providerName: "自定义", needsKey: true,
    },
    llmProviders: [],
    llmLog: { days: 7, total: 0, hit: 0, miss: 0, error: 0, lastTs: 0 },
    maxRows: 50, maxKeywords: 10, maxKeywordLen: 30, maxReplyLen: 500, platformHint: "",
  },
  kwDraft: [],
  // 语义兜底的三个输入框被用户改过没有 —— 改过就别用服务端数据覆盖
  llmDirty: false,
  // 「拉取模型」拿回来的模型名（只用于输入框的候选，不落盘）
  llmModels: [],
};

/** 后端若返回 {status:"ok", data:{...}}，bridge 会自动拆包；这里对两种形态都兼容。 */
function unwrap(res) {
  if (res && typeof res === "object" && res.status === "ok" && "data" in res) {
    return res.data;
  }
  return res;
}

const errText = (e) => (e && e.message ? e.message : e);

/** 每个区自带一条提示条（日报测试在一块、名言库在一块、缓存维护在一块），别互相盖掉。 */
function bannerIn(node, kind, text) {
  if (!node) return;
  node.className = "banner show " + kind;
  node.textContent = text;
}

function clearBannerIn(node) {
  if (!node) return;
  node.className = "banner";
  node.textContent = "";
}

function banner(kind, text) {
  bannerIn(els.banner, kind, text);
}

function clearBanner() {
  clearBannerIn(els.banner);
}

function fmtTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

function statusTag(status, label, cls) {
  const span = document.createElement("span");
  span.className = "tag " + (cls || status || "skipped");
  span.textContent = label || status || "未知";
  return span;
}

function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined && text !== null) n.textContent = text;
  return n;
}

/** umo -> 面板上显示的名字（优先备注，其次「群 1234」） */
function nameOf(umo) {
  const t = state.targets.find((x) => x.umo === umo);
  return t ? t.label : umo;
}

// ---------------------------------------------------------------- 目标会话

function syncButtons() {
  const n = state.selected.size;
  els.btnPush.textContent = n ? `立即推送日报测试（${n} 个会话）` : "立即推送日报测试";
  els.btnRemind.textContent = n ? `测试赛前提醒（${n} 个会话）` : "测试赛前提醒";
  els.btnPush.disabled = n === 0;
  els.btnRemind.disabled = n === 0;
  els.targetsHint.textContent = state.targets.length
    ? `${n} / ${state.targets.length} 已勾选`
    : "";
}

function setBusy(on) {
  [els.btnPush, els.btnRemind, els.btnReset, els.btnRefresh,
   els.btnAll, els.btnNone, els.btnUnread].forEach((b) => {
    if (b) b.disabled = on;
  });
  if (!on) syncButtons();
}

async function saveAlias(umo, value, btn) {
  const old = btn.textContent;
  btn.disabled = true;
  btn.textContent = "保存中…";
  try {
    const data = unwrap(await bridge.apiPost("alias", { umo, alias: value }));
    if (!data || data.ok === false) {
      banner("err", (data && data.message) || "备注保存失败");
    } else {
      banner("ok", data.message);
      await loadStatus({ keepBanner: true, keepDetail: true });
    }
  } catch (e) {
    banner("err", "备注保存失败：" + errText(e));
  } finally {
    btn.disabled = false;
    btn.textContent = old;
  }
}

function renderTargets() {
  els.targets.innerHTML = "";
  if (!state.targets.length) {
    els.targets.className = "empty";
    els.targets.textContent = "还没有任何订阅会话 —— 在群里 @机器人 发 /订阅日报 即可加入。";
    syncButtons();
    return;
  }
  els.targets.className = "";
  const ul = el("ul", "targets");
  state.targets.forEach((t) => {
    const li = el("li");

    const line = el("label", "pickline");
    const cb = el("input", "pick");
    cb.type = "checkbox";
    cb.value = t.umo;
    cb.checked = state.selected.has(t.umo);
    cb.addEventListener("change", () => {
      if (cb.checked) state.selected.add(t.umo);
      else state.selected.delete(t.umo);
      syncButtons();
    });
    const name = el("span", "name" + (t.alias ? "" : " unnamed"), t.label);
    line.append(cb, name, el("span", "umo", t.umo));
    li.appendChild(line);

    li.appendChild(
      statusTag(t.sentToday ? "sent" : "skipped", t.sentToday ? "今天已收到日报" : "今天还没发")
    );
    if (t.by) li.appendChild(el("span", "label", "由 " + t.by + " 订阅"));

    const box = el("span", "aliasbox");
    const input = el("input", "alias-input");
    input.type = "text";
    input.maxLength = 24;
    input.placeholder = t.kind === "group" ? "备注，如 计科2201群" : "备注";
    input.value = t.alias || "";
    const btn = el("button", "mini", "保存备注");
    btn.type = "button";
    btn.addEventListener("click", () => saveAlias(t.umo, input.value, btn));
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        saveAlias(t.umo, input.value, btn);
      }
    });
    box.append(input, btn);
    li.appendChild(box);

    ul.appendChild(li);
  });
  els.targets.appendChild(ul);
  syncButtons();
}

// ---------------------------------------------------------------- 提醒计划

function renderPlan() {
  els.plan.innerHTML = "";
  const items = state.reminders || [];
  const meta = state.plan || {};
  const lead = meta.lead === undefined ? "—" : meta.lead;

  if (meta.enabled === false) {
    els.planHint.textContent = "提醒已关闭";
  } else {
    // 1.9.7：同一时刻开赛的多场会合并成一条 —— 在标题行先说清，否则「6 场」和
    // 「实际只收到 1 条」对不上，看着像漏了 5 场。
    // 1.9.8：测试也走同一口径，所以「测试赛前提醒」点下去会直接看到合并后的样子。
    const mergeNote = meta.merge === false ? "" : " · 同一时刻多场合并成一条（测试同样合并）";
    els.planHint.textContent =
      `开赛前 ${lead} 分钟提醒 · 未来 ${meta.hours || "?"} 小时内 ${meta.count || 0} 场${mergeNote}`;
  }

  if (!items.length) {
    els.plan.className = "empty";
    els.plan.textContent = meta.enabled === false
      ? "赛前提醒已关闭（把「赛前提醒提前量」设为大于 0 即可开启）。"
      : `未来 ${meta.hours || "?"} 小时内没有比赛（或赛程缓存还没抓到）。` +
        "点「测试赛前提醒」时会自动改用最近的一场比赛来渲染文案。";
    return;
  }

  els.plan.className = "";
  const ul = el("ul", "plan");
  items.forEach((it, i) => {
    const li = el("li");
    const line = el("label");

    const radio = el("input");
    radio.type = "radio";
    radio.name = "plan";
    radio.value = it.id;
    radio.checked = state.picked ? state.picked === it.id : i === 0;
    radio.addEventListener("change", () => {
      state.picked = it.id;
    });

    const title = el("span", "ptitle", `${it.emoji || ""}${it.platformName} · ${it.title}`.trim());
    const time = el(
      "span",
      "ptime",
      `⏰ ${it.remindText} 提醒 · ${it.startText} 开赛（还有 ${it.minutesToStart} 分钟）`
    );
    line.append(radio, title, time);
    li.appendChild(line);

    if (it.phase === "window") li.appendChild(statusTag("failed", "正在提醒窗口内"));
    else if (it.phase === "off") li.appendChild(statusTag("skipped", "提醒已关闭"));
    else li.appendChild(statusTag("info", "待提醒"));

    // 1.9.7：与它同一时刻开赛的还有几场 —— 这些会一起装进同一条消息，
    // 所以「待提醒」的场次不一定等于「会发几条」。
    if (meta.merge !== false && Number(it.mergeCount) > 1) {
      li.appendChild(statusTag("info", `同时刻 ${it.mergeCount} 场 → 合并 1 条`));
    }

    if (it.remindedCount > 0) {
      li.appendChild(
        statusTag("sent", `已提醒 ${it.remindedCount}/${it.subs || 0}`, "sent")
      );
    }
    ul.appendChild(li);
  });
  els.plan.appendChild(ul);
}

// ---------------------------------------------------------------- 名言库（1.6.0）

/** 服务端返回的整份名言库数据直接接管（增删屏蔽都会返回刷新后的版本，省一次往返） */
function applyQuotes(data) {
  if (!data || typeof data !== "object") return;
  state.quotes = {
    items: data.items || [],
    stats: data.stats || {},
    cats: data.cats || [],
    truncated: !!data.truncated,
    enabledCats: data.enabledCats || [],
    maxLength: data.maxLength || 60,
    maxCustom: data.maxCustom || 200,
  };
  if (state.quotes.maxLength) {
    els.quoteNewText.maxLength = state.quotes.maxLength;
  }
  fillQuoteCats();
  renderQuotes();
}

function fillQuoteCats() {
  const cats = state.quotes.cats || [];
  const cur = state.qFilter.cat;
  els.quoteCat.innerHTML = "";
  cats.forEach((c) => {
    const value = Array.isArray(c) ? c[0] : c.id;
    const label = Array.isArray(c) ? c[1] : c.label;
    const opt = el("option", "", label);
    opt.value = value === undefined || value === null ? "" : String(value);
    els.quoteCat.appendChild(opt);
  });
  els.quoteCat.value = cur;
}

function filteredQuotes() {
  const f = state.qFilter;
  const kw = f.kw.trim().toLowerCase();
  return (state.quotes.items || []).filter((q) => {
    if (f.onlyBlocked && !q.blocked) return false;
    if (f.cat && q.cat !== f.cat) return false;
    if (kw) {
      const hit = String(q.text || "").toLowerCase().indexOf(kw) >= 0;
      const hitBy = String(q.by || "").toLowerCase().indexOf(kw) >= 0;
      if (!hit && !hitBy) return false;
    }
    return true;
  });
}

function quoteStateText(q) {
  if (q.blocked) return "已屏蔽（不会被抽到）";
  if (!q.catOn) return "分类未启用";
  return "可用";
}

function quoteRow(q) {
  const li = el("li", q.blocked ? "off" : "");
  li.appendChild(
    statusTag(
      q.blocked ? "denied" : q.catOn ? "sent" : "skipped",
      quoteStateText(q),
      q.blocked ? "denied" : q.catOn ? "sent" : "skipped"
    )
  );
  // 用 textContent 而不是 innerHTML：句子来自配置/用户输入，绝不能当 HTML 解析
  li.appendChild(el("span", "qtext", "〖" + q.text + "〗"));
  if (q.by) li.appendChild(el("span", "qby", "—— " + q.by));
  li.appendChild(statusTag("info", q.catLabel || q.cat || "自定义"));
  li.appendChild(statusTag("skipped", q.source === "custom" ? "自定义" : "内置"));

  const toggle = el("button", "mini", q.blocked ? "恢复" : "屏蔽");
  toggle.type = "button";
  toggle.addEventListener("click", () =>
    doQuote(q.blocked ? "unblock" : "block", { id: q.id }, toggle, q.blocked ? "恢复中…" : "屏蔽中…")
  );
  li.appendChild(toggle);

  if (q.source === "custom") {
    const del = el("button", "mini", "删除");
    del.type = "button";
    del.addEventListener("click", () => {
      if (window.confirm("删除这条自定义名言？\n\n〖" + q.text + "〗")) {
        doQuote("del", { id: q.id }, del, "删除中…");
      }
    });
    li.appendChild(del);
  }
  return li;
}

function renderQuotes() {
  const st = state.quotes.stats || {};
  const bits = [];
  if (st.total !== undefined) bits.push(`共 ${st.total} 条`);
  if (st.eligible !== undefined) bits.push(`可抽取 ${st.eligible}`);
  if (st.blocked) bits.push(`已屏蔽 ${st.blocked}`);
  if (st.custom) bits.push(`自定义 ${st.custom}`);
  els.quotesHint.textContent = bits.join(" · ");
  els.btnOnlyBlocked.textContent = state.qFilter.onlyBlocked ? "显示全部" : "只看已屏蔽";

  const rows = filteredQuotes();
  const total = (state.quotes.items || []).length;
  els.quotes.innerHTML = "";
  if (!total) {
    els.quotes.className = "empty";
    els.quotes.textContent = "名言库是空的（配置里把分类全关了？）。";
    return;
  }
  if (!rows.length) {
    els.quotes.className = "empty";
    els.quotes.textContent = `没有符合当前筛选的名言（全库共 ${total} 条）—— 点「重置筛选」看全部。`;
    return;
  }
  els.quotes.className = "";
  const ul = el("ul", "quotes");
  rows.forEach((q) => ul.appendChild(quoteRow(q)));
  els.quotes.appendChild(ul);
  if (state.quotes.truncated) {
    els.quotes.appendChild(el("div", "label", "（名言太多，这里只列了一部分）"));
  }
  if (rows.length !== total) {
    els.quotes.appendChild(el("div", "label", `（筛选出 ${rows.length} / ${total} 条）`));
  }
}

async function doQuote(action, body, btn, busyText) {
  const old = btn.textContent;
  btn.disabled = true;
  btn.textContent = busyText;
  clearBannerIn(els.quoteBanner);
  try {
    const data = unwrap(await bridge.apiPost("quote", Object.assign({ action }, body || {})));
    if (data && data.quotes) applyQuotes(data.quotes);
    if (!data || data.ok === false) {
      bannerIn(els.quoteBanner, "err", (data && data.message) || "操作没有完成");
    } else {
      bannerIn(els.quoteBanner, "ok", data.message || "已保存");
    }
  } catch (e) {
    bannerIn(els.quoteBanner, "err", "名言库操作失败：" + errText(e));
  } finally {
    btn.disabled = false;
    btn.textContent = old;
  }
}

async function doQuoteAdd() {
  const text = els.quoteNewText.value.trim();
  const by = els.quoteNewBy.value.trim();
  if (!text) {
    bannerIn(els.quoteBanner, "warn", "先填一句名言正文再点「添加」。");
    els.quoteNewText.focus();
    return;
  }
  await doQuote("add", { text, by }, els.btnQuoteAdd, "保存中…");
  // 只有真的写进去了才清输入框：失败了用户还能改一改重试
  const st = state.quotes.items || [];
  if (st.some((q) => q.text === text && q.source === "custom")) {
    els.quoteNewText.value = "";
    els.quoteNewBy.value = "";
  }
}

// ---------------------------------------------------------------- 附加通知（1.8.10）
//
// 用户原话：「这个部分的日期请使用专用的日期选择 不要手动填 减少错误」。
// AstrBot 的配置表单（_conf_schema.json）**没有日期控件** —— 未知类型一律退化成
// 普通文本框，正是用户截图里那个要手打 `10.26` 的框。所以日期选择器做在这里：
// 原生 <input type="date">（浏览器自带日历），值恒为 YYYY-MM-DD。
// 保存写回**同一份** daily_notices 配置，定时推送 / 手动 /日报 读的就是它。
//
// 另外两件为了「减少错误」做的事：
//   * 每条实时标状态（今天范围内 / 还没开始 / 已结束 / 不限时间 / 开始晚于结束），
//     不用脑内推演「今天到底在不在范围里」；
//   * 底部「今天这条日报的结尾预览」按当前编辑内容实时算，看到的就是会发出去的。

/** 编辑区每行的状态徽章节点（重建列表时同步刷新，避免用 querySelector 到处找） */
let noticeTags = [];

function noticeStateOf(row) {
  const s = String((row && row.start) || "").trim();
  const e = String((row && row.end) || "").trim();
  const today = state.notices.today || "";
  // ISO 日期串（YYYY-MM-DD）直接按字典序比大小就是时间先后，不用建 Date 对象
  if (s && e && s > e) return { code: "reversed", cls: "denied", label: "开始晚于结束" };
  if (!s && !e) return { code: "always", cls: "info", label: "不限时间" };
  if (s && today && today < s) return { code: "future", cls: "skipped", label: "还没开始" };
  if (e && today && today > e) return { code: "past", cls: "skipped", label: "已结束" };
  return { code: "in", cls: "sent", label: "今天范围内" };
}

/** 今天实际会被附上的那几行（口径与 core/notices.resolve 一致：范围内 + 不限时间） */
function noticeLines(rows) {
  const out = [];
  (rows || []).forEach((row) => {
    const t = String((row && row.text) || "").trim();
    if (!t) return;
    const st = noticeStateOf(row);
    if (st.code !== "in" && st.code !== "always") return;
    if (out.indexOf(t) < 0) out.push(t); // 同一条重复填了只出一次
  });
  return out;
}

function noticeKey(rows) {
  return JSON.stringify(
    (rows || []).map((r) => [
      String((r && r.text) || "").trim(),
      String((r && r.start) || ""),
      String((r && r.end) || ""),
    ])
  );
}

function noticeIsDirty() {
  return noticeKey(state.noticeDraft) !== noticeKey(state.notices.items);
}

function updateNoticeDirty() {
  const dirty = noticeIsDirty();
  if (els.noticeDirty) els.noticeDirty.textContent = dirty ? "有未保存的修改" : "";
  if (els.btnNoticeSave) els.btnNoticeSave.disabled = !dirty;
}

function renderNoticePreview() {
  const draft = state.noticeDraft;
  const lines = noticeLines(draft);
  const today = state.notices.today || "";
  if (els.noticePreviewTitle) {
    els.noticePreviewTitle.textContent = today
      ? `今天（${today}）这条日报的结尾预览`
      : "今天这条日报的结尾预览";
  }
  if (!lines.length) {
    els.noticePreview.textContent = draft.length
      ? "（今天一条都不在范围内 —— 日报末尾不会附加任何内容，连分割线也不会出现）"
      : "（没有通知 —— 日报末尾不会附加任何内容）";
    return;
  }
  const parts = [];
  if (state.notices.divider) parts.push(state.notices.divider);
  lines.forEach((t) => parts.push(t));
  els.noticePreview.textContent = parts.join("\n");
}

function refreshNoticeTag(i) {
  const tag = noticeTags[i];
  if (!tag) return;
  const st = noticeStateOf(state.noticeDraft[i]);
  tag.className = "tag " + st.cls;
  tag.textContent = st.label;
}

function afterNoticeEdit(i) {
  refreshNoticeTag(i);
  renderNoticePreview();
  updateNoticeDirty();
}

function noticeRowNode(row, i) {
  const wrap = el("div", "notice-row");
  wrap.dataset.i = String(i);

  wrap.appendChild(el("span", "nidx", String(i + 1)));

  const text = el("input", "notice-text");
  text.type = "text";
  text.placeholder = "通知内容，如：本周六晚 7 点协会例会，地点 A305。";
  text.maxLength = state.notices.maxLen || 300;
  text.value = row.text || "";
  text.addEventListener("input", () => {
    state.noticeDraft[i].text = text.value;
    afterNoticeEdit(i);
  });
  wrap.appendChild(text);

  const mkDate = (which, label, val) => {
    const box = el("label", "ndate-wrap");
    box.appendChild(el("span", "nd", label));
    const inp = el("input", "notice-date");
    inp.type = "date"; // ← 原生日历，这就是「不用手填日期」
    inp.value = val || "";
    inp.title = label === "开始" ? "留空 = 不限开始时间" : "留空 = 不限结束时间";
    inp.addEventListener("change", () => {
      state.noticeDraft[i][which] = inp.value || "";
      afterNoticeEdit(i);
    });
    box.appendChild(inp);
    return box;
  };
  wrap.appendChild(mkDate("start", "开始", row.start));
  wrap.appendChild(mkDate("end", "结束", row.end));

  const tag = el("span", "tag");
  const st = noticeStateOf(row);
  tag.className = "tag " + st.cls;
  tag.textContent = st.label;
  noticeTags[i] = tag;
  wrap.appendChild(tag);

  const del = el("button", "mini", "删除");
  del.type = "button";
  del.addEventListener("click", () => {
    state.noticeDraft.splice(i, 1);
    renderNotices();
  });
  wrap.appendChild(del);

  return wrap;
}

function renderNotices() {
  const draft = state.noticeDraft || [];
  els.notices.innerHTML = "";
  noticeTags = [];
  if (!draft.length) {
    els.notices.className = "notice-list empty";
    els.notices.appendChild(
      el("div", "", "还没有通知。点「加一条」开始填 —— 日期点开日历选，不用手打。")
    );
  } else {
    els.notices.className = "notice-list";
    draft.forEach((row, i) => els.notices.appendChild(noticeRowNode(row, i)));
  }
  const n = draft.length;
  if (els.noticeHint) els.noticeHint.textContent = n ? `共 ${n} 条` : "暂无";
  const max = state.notices.maxItems || 20;
  if (els.btnNoticeAdd) els.btnNoticeAdd.disabled = n >= max;
  renderNoticePreview();
  updateNoticeDirty();
}

/** 服务端返回的整份通知数据接管（拉状态、保存后都用它刷新） */
function applyNotices(data) {
  if (!data || typeof data !== "object") return;
  const items = (data.items || []).map((it) => ({
    text: String((it && it.text) || ""),
    start: String((it && it.start) || ""),
    end: String((it && it.end) || ""),
    bad: !!(it && it.bad),
    reversed: !!(it && it.reversed),
  }));
  state.notices = {
    items,
    today: data.today || "",
    divider: data.divider === undefined || data.divider === null ? "---" : String(data.divider),
    preview: data.preview || "",
    maxLen: data.maxLen || 300,
    maxItems: data.maxItems || 20,
  };
  state.noticeDraft = items.map((it) => ({ text: it.text, start: it.start, end: it.end }));
  renderNotices();

  // 配置页里手填的奇怪写法：面板已经翻译成日历日期了，但得告诉用户一声，
  // 否则他会以为「我明明写的 10.26，怎么变成 2026-10-26 了」
  const bad = items.filter((it) => it.bad);
  const rev = items.filter((it) => it.reversed);
  if (bad.length || rev.length) {
    const why = [];
    if (bad.length) why.push(`${bad.length} 条日期认不出来（已按「不限」处理）`);
    if (rev.length) why.push(`${rev.length} 条开始日期晚于结束（已自动对调显示）`);
    bannerIn(
      els.noticeBanner,
      "warn",
      "配置里的旧写法：" + why.join("；") + "。\n确认日期无误后点「保存通知」，就会固化成日历日期。"
    );
  }
}

function addNoticeRow() {
  const max = state.notices.maxItems || 20;
  if (state.noticeDraft.length >= max) {
    bannerIn(els.noticeBanner, "warn", `最多 ${max} 条通知，请先删掉一些再添加。`);
    return;
  }
  clearBannerIn(els.noticeBanner);
  state.noticeDraft.push({ text: "", start: "", end: "" });
  renderNotices();
  const boxes = els.notices.querySelectorAll ? els.notices.querySelectorAll("input.notice-text") : [];
  const last = boxes[boxes.length - 1];
  if (last && typeof last.focus === "function") last.focus();
}

function reloadNotices() {
  // 撤销修改：把草稿按服务器上那份重建（脏数据、误删都一并还原）
  state.noticeDraft = (state.notices.items || []).map((it) => ({
    text: it.text,
    start: it.start,
    end: it.end,
  }));
  clearBannerIn(els.noticeBanner);
  renderNotices();
}

async function doNoticeSave() {
  const btn = els.btnNoticeSave;
  const old = btn.textContent;
  btn.disabled = true;
  btn.textContent = "保存中…";
  clearBannerIn(els.noticeBanner);
  try {
    const items = state.noticeDraft.map((r) => ({
      text: r.text,
      start: r.start || "",
      end: r.end || "",
    }));
    const data = unwrap(await bridge.apiPost("notice", { action: "save", items }));
    if (data && data.notices) applyNotices(data.notices);
    if (!data || data.ok === false) {
      bannerIn(els.noticeBanner, "err", (data && data.message) || "保存没有完成");
    } else {
      bannerIn(els.noticeBanner, "ok", data.message || "已保存");
    }
  } catch (e) {
    bannerIn(els.noticeBanner, "err", "保存失败：" + errText(e));
  } finally {
    btn.textContent = old;
    updateNoticeDirty(); // 出错时仍保留「有未保存的修改」，可以改完再存
  }
}

// ---------------------------------------------------------------- 关键词回复（1.9.0）
//
// 与 ⑥ 附加通知同一套思路：先在草稿里编辑，点「保存」才写回配置（写的是**同一份**
// keyword_replies，指令 /关键词 改的也是它）。区别只有一个 ——
// 关键词有**唯一性**约束（用户明确要求「不得关键词重复」）：
//   * 每敲一个字就重算一次重复，重复的输入框当场标红；
//   * 点保存前再拦一道，明确说「哪两行重了」；
//   * 服务端 `core/keywords.validate()` 还会独立校验一遍（不只靠前端拦）。

/** 与服务端 core/keywords.normalize 对齐：全角→半角、压缩空白、小写。 */
function kwNorm(s) {
  return String(s || "")
    .replace(/[\uFF01-\uFF5E]/g, (c) => String.fromCharCode(c.charCodeAt(0) - 0xfee0))
    .replace(/[\u3000]/g, " ")
    .trim()
    .replace(/\s+/g, " ")
    .toLowerCase();
}

/** 拆关键词：与服务端同一个分隔符集合（不含空格 —— 带空格的词是合法的） */
function kwSplit(raw) {
  return String(raw || "")
    .split(/[,，、;；|\n\r]+/)
    .map((x) => x.trim())
    .filter(Boolean);
}

/** `{归一化词: [行下标…]}`，只返回重复的。
 *
 * 只统计**启用**的行（2.0.1）：关掉的行不参与匹配，它和别的行撞词不会造成
 * 「不知道该回哪句」，标红只会让人白紧张。
 */
function kwDupMap(rows) {
  const seen = {};
  (rows || []).forEach((row, i) => {
    if (row && row.enabled === false) return;
    kwSplit(row.keywords).forEach((kw) => {
      const k = kwNorm(kw);
      if (!k) return;
      (seen[k] = seen[k] || []).push(i);
    });
  });
  const out = {};
  Object.keys(seen).forEach((k) => {
    if (seen[k].length > 1) out[k] = seen[k];
  });
  return out;
}

function kwKey(rows) {
  return JSON.stringify(
    (rows || []).map((r) => [
      kwNorm(r.keywords),
      String(r.reply || ""),
      r.mode === "all" ? "all" : "any",
      r.enabled === false ? 0 : 1,
    ])
  );
}

function kwIsDirty() {
  return kwKey(state.kwDraft) !== kwKey(state.keywords.items || []);
}

function updateKeywordDirty() {
  const dirty = kwIsDirty();
  if (els.kwDirty) els.kwDirty.textContent = dirty ? "有未保存的修改" : "";
  if (els.btnKwSave) els.btnKwSave.disabled = !dirty;
}

/** 每行的输入框与徽章（重建列表时同步刷新；编辑时也靠它只更新徽章、不重建 DOM） */
let kwNodes = [];
/** 拖动排序（2.0.3）：正在拖的是第几行；-1 = 没在拖。 */
let kwDragFrom = -1;

function kwRowNode(row, i, dupMap) {
  const wrap = el("div", "kw-row");
  wrap.dataset.i = String(i);
  if (row.enabled === false) wrap.classList.add("kw-off");

  // 行开关（2.0.1）：关掉 = 这一行不参与回复，但**不删数据** ——
  // 用户原话「这样比删除更方便」。点一下即时保存，不跟「保存」按钮绑在一起：
  // 关掉一行是「立刻别再回这句」，中间留一段没保存的空窗没意义。
  const toggle = el("label", "kw-toggle");
  const box = document.createElement("input");
  box.type = "checkbox";
  box.className = "kw-switch";
  box.checked = row.enabled !== false;
  box.title = box.checked
    ? "这一行正在生效，点一下暂时关掉（不会删掉内容）"
    : "这一行已禁用，点一下重新启用";
  box.addEventListener("change", () => {
    setKeywordRowEnabled(i, box.checked);
  });
  toggle.appendChild(box);
  wrap.appendChild(toggle);

  wrap.appendChild(el("span", "nidx", String(i + 1)));

  // 拖动排序（2.0.3）：行顺序 = 优先级 —— 越靠前的行越先命中（多行同时命中只回最靠前那行）。
  // 只有手柄 draggable：整行可拖的话，在输入框里选字 / 点按钮都会变成拖行，没法正常编辑。
  const handle = el("span", "kw-handle", "⋮⋮");
  handle.draggable = true;
  handle.setAttribute("draggable", "true"); // 有的环境不反射 draggable 属性，两个都写
  handle.title = "按住拖动调整顺序（越靠前优先级越高）";
  handle.setAttribute("aria-label", `拖动第 ${i + 1} 行调整顺序`);
  handle.addEventListener("dragstart", (e) => {
    kwDragFrom = i;
    wrap.classList.add("kw-dragging");
    if (e.dataTransfer) {
      try {
        e.dataTransfer.effectAllowed = "move";
        e.dataTransfer.setData("text/plain", String(i));
      } catch (_e) {
        /* 某些环境 dataTransfer 只读 —— 真正的下标用 kwDragFrom，不靠它 */
      }
    }
  });
  handle.addEventListener("dragend", () => {
    kwDragFrom = -1;
    clearKwDropMarks();
  });
  wrap.appendChild(handle);

  wrap.addEventListener("dragover", (e) => {
    if (kwDragFrom < 0 || kwDragFrom === i) return;
    if (e.preventDefault) e.preventDefault();
    if (e.dataTransfer) {
      try {
        e.dataTransfer.dropEffect = "move";
      } catch (_e) { /* 同上 */ }
    }
    wrap.classList.add("kw-drop");
  });
  wrap.addEventListener("dragleave", () => wrap.classList.remove("kw-drop"));
  wrap.addEventListener("drop", (e) => {
    if (e.preventDefault) e.preventDefault();
    wrap.classList.remove("kw-drop");
    const from = kwDragFrom;
    if (from < 0 || from === i) return;
    moveKeywordRow(from, i);
  });

  // 逻辑关系：与 = 所有词都出现才回；或 = 任一出现就回（默认，兼容老配置）
  const mode = el("select", "kw-mode");
  [
    ["any", "或"],
    ["all", "与"],
  ].forEach(([val, label]) => {
    const opt = el("option", "", label);
    opt.value = val;
    if ((row.mode === "all" ? "all" : "any") === val) opt.selected = true;
    mode.appendChild(opt);
  });
  mode.title = "或 = 任意一个关键词出现就回；与 = 所有关键词都出现才回";
  mode.addEventListener("change", () => {
    state.kwDraft[i].mode = mode.value === "all" ? "all" : "any";
    updateKeywordDirty();
  });
  wrap.appendChild(mode);

  const kws = el("input", "kw-keywords");
  kws.type = "text";
  kws.maxLength = (state.keywords.maxKeywords || 10) * ((state.keywords.maxKeywordLen || 30) + 2);
  kws.placeholder = "关键词，多个用逗号隔开（如 牛客,nowcoder）";
  kws.value = row.keywords || "";
  const dupKeys = kwSplit(row.keywords).filter((k) => dupMap[kwNorm(k)]);
  if (dupKeys.length) kws.classList.add("dup");
  kws.addEventListener("input", () => {
    state.kwDraft[i].keywords = kws.value;
    refreshKeywordRows(); // 重复是相对的：改了这行，别的行也要跟着标红/取消标红
    updateKeywordDirty();
  });
  wrap.appendChild(kws);

  // 回答框是多行 textarea（2.0.2）：用户要「多行输出，条理清晰」——
  // 以前是单行 input，回车没处使、粘贴多行还会被压成一行，分点内容根本写不进去。
  // 回车换行，高度随内容自动长（最多 240px，再多内部滚动）。
  const reply = el("textarea", "kw-reply");
  reply.rows = 1;
  reply.maxLength = state.keywords.maxReplyLen || 500;
  reply.placeholder = "命中后回复的内容（回车换行，发到群里按原样分行显示）";
  reply.value = row.reply || "";
  reply.addEventListener("input", () => {
    state.kwDraft[i].reply = reply.value;
    autoGrowKwReply(reply);
    refreshKeywordRows();
    updateKeywordDirty();
  });
  wrap.appendChild(reply);

  const tag = el("span", "tag");
  wrap.appendChild(tag);

  const del = el("button", "mini", "删除");
  del.type = "button";
  del.addEventListener("click", () => {
    state.kwDraft.splice(i, 1);
    renderKeywords();
  });
  wrap.appendChild(del);

  kwNodes[i] = { input: kws, tag, wrap, reply };
  return wrap;
}

/** 多行回答框按内容长高（2.0.2）。
 *
 * 先置 auto 再读 scrollHeight —— 不这样写，删行时高度只增不减。
 * scrollHeight 为 0（jsdom 没有布局 / 尚未挂到文档）时什么都不做：
 * 别把高度写成 0，那样真浏览器里的框会塌成一条线。
 */
function autoGrowKwReply(t) {
  if (!t || !t.style) return;
  const max = 240;
  t.style.height = "auto";
  const h = t.scrollHeight;
  if (h) t.style.height = Math.min(Math.max(h, 32), max) + "px";
}

/** 清掉拖动高亮（松手 / 放下时都走这里）。 */
function clearKwDropMarks() {
  if (!els.keywords || !els.keywords.querySelectorAll) return;
  Array.prototype.forEach.call(els.keywords.querySelectorAll(".kw-row"), (r) => {
    r.classList.remove("kw-drop", "kw-dragging");
  });
}

/** 把第 from 行挪到第 to 行的位置（2.0.3）。顺序就是优先级：越靠前越先命中。
 *
 * 和「加一行 / 删除」一样只改草稿，不即时落盘 —— 拖错还能再拖回来。
 * 面板会亮起「有未保存的修改」，点「保存」才写进配置（点「撤销修改」全部还原）。
 */
function moveKeywordRow(from, to) {
  const draft = state.kwDraft || [];
  if (from === to || from < 0 || to < 0 || from >= draft.length || to >= draft.length) return false;
  const moved = draft.splice(from, 1)[0];
  draft.splice(to, 0, moved);
  kwDragFrom = -1;
  renderKeywords();
  return true;
}

/** 开/关一行（2.0.1）。改草稿 → 立刻重渲染 → **立即保存**。
 *
 * 为什么不跟「保存」按钮走：关掉一行是「马上别再回这句」的动作。
 * 让人再点一次保存，中间那段时间群里照样会收到不该发的回复 ——
 * 用户要的是「比删除方便」，不是「比删除多一步」。
 */
function setKeywordRowEnabled(i, on) {
  const row = state.kwDraft[i];
  if (!row) return;
  row.enabled = !!on;
  renderKeywords();
  const name = String(row.keywords || "").trim() || `第 ${i + 1} 行`;
  doKeywordSave(
    on ? `已启用「${name}」，现在会参与回复` : `已禁用「${name}」，这一行不会再自动回复`
  );
}

/** 重算所有行的徽章与标红（不重建 DOM，所以输入框焦点与光标位置都不会丢） */
function refreshKeywordRows() {
  kwNodes = kwNodes || [];
  kwNodes.forEach((node, i) => {
    if (node) refreshKeywordRow(i, node.input, node.tag, node.wrap);
  });
  updateKwHint();
}

/** 单行徽章：禁用 > 重复 > 缺项 > 正常 */
function refreshKeywordRow(i, input, tag, wrap) {
  const row = state.kwDraft[i] || {};
  const words = kwSplit(row.keywords);
  const dupMap = kwDupMap(state.kwDraft);
  const dups = words.filter((k) => dupMap[kwNorm(k)]);
  const off = row.enabled === false;
  if (input) input.classList.toggle("dup", dups.length > 0 && !off);
  if (wrap) wrap.classList.toggle("kw-off", off);
  if (!tag) return;
  if (off) {
    tag.className = "tag skipped";
    tag.textContent = "已禁用";
  } else if (dups.length) {
    tag.className = "tag denied";
    tag.textContent = "重复：" + dups.join("、");
  } else if (!words.length) {
    tag.className = "tag skipped";
    tag.textContent = "没填关键词";
  } else if (!String(row.reply || "").trim()) {
    tag.className = "tag skipped";
    tag.textContent = "没填回答";
  } else {
    tag.className = "tag sent";
    // 多行回答（2.0.2）：多行时把行数标出来，一眼看出「这条在群里会分几行」
    const nLines = String(row.reply || "").replace(/\r\n?/g, "\n").split("\n").length;
    tag.textContent =
      (words.length > 1 ? `${words.length} 个词` : "1 个词") + (nLines > 1 ? ` · ${nLines} 行` : "");
  }
}

function updateKwHint() {
  if (!els.kwHint) return;
  const draft = state.kwDraft || [];
  const nDup = Object.keys(kwDupMap(draft)).length;
  const nOff = draft.filter((r) => r && r.enabled === false).length;
  const bits = [`共 ${draft.length} 行`];
  if (nOff) bits.push(`禁用 ${nOff}`);
  if (nDup) bits.push(`${nDup} 个词重复`);
  els.kwHint.textContent = draft.length ? bits.join(" · ") : "暂无";
}

function renderKeywords() {
  const draft = state.kwDraft || [];
  const dupMap = kwDupMap(draft);
  els.keywords.innerHTML = "";
  kwNodes = []; // 重建列表：旧节点全部作废，别让 refreshKeywordRows 摸到游离节点
  if (!draft.length) {
    els.keywords.className = "notice-list empty";
    els.keywords.appendChild(
      el("div", "", "还没有关键词。点「加一行」—— 一行可以挂多个词，它们共用一个回答。")
    );
  } else {
    els.keywords.className = "notice-list";
    draft.forEach((row, i) => els.keywords.appendChild(kwRowNode(row, i, dupMap)));
  }
  if (els.btnKwAdd) els.btnKwAdd.disabled = draft.length >= (state.keywords.maxRows || 50);
  // 回答框按已有内容长高（2.0.2）：必须在挂进文档之后量 scrollHeight 才准
  kwNodes.forEach((node) => node && autoGrowKwReply(node.reply));
  refreshKeywordRows(); // 首次渲染就把徽章 / 标红算出来
  updateKwHint();
  updateKeywordDirty();
}

/** 服务端返回的整份关键词数据接管；`onlyHeader` = 有未保存修改时只同步开关与提示 */
/**
 * 「为什么没回」的面板提示（1.9.1）。
 *
 * 用户 2026-12-01 的现场：表填好了、群里也说话了，就是一句都不回，而且看不出原因。
 * 这两个状态必须在面板上直说，而不是让人去猜：
 *   * 暂停中 —— 表里有多少行都不会生效；
 *   * 有不完整的行 —— 缺回答的行运行时会静默跳过。
 */
/**
 * 分词门槛的状态与开关（1.9.2）。
 *
 * 门槛的作用是让关键词「作为独立的词出现」才算命中，避免短词被更长的词吞掉。
 * 词表随插件内置，但万一文件缺失 / 损坏，运行时会静默退回子串匹配 ——
 * 这种「看起来开了其实没开」的状态必须在面板上说出来。
 */
function renderGateHint() {
  const kw = state.keywords || {};
  const seg = kw.segmenter || {};
  if (els.kwGate) els.kwGate.checked = kw.wordGate !== false;
  if (!els.kwGateHint) return;
  let text = "";
  if (kw.wordGate === false) {
    text = "分词门槛已关闭：关键词只要在句子里连续出现就会回复（短词可能被更长的词吞掉）。";
  } else if (!seg.available) {
    text = `分词门槛已开启，但词表不可用（${seg.error || "未知原因"}），实际按子串匹配。`;
  } else {
    text = `分词门槛已开启：内置词表 ${Number(seg.words || 0).toLocaleString()} 词，关键词需作为独立的词出现。`;
  }
  els.kwGateHint.textContent = text;
  els.kwGateHint.classList.toggle("warn-text", kw.wordGate === false || !seg.available);
}

async function doKeywordGate() {
  const want = !!(els.kwGate && els.kwGate.checked);
  clearBannerIn(els.kwBanner);
  try {
    const data = unwrap(await bridge.apiPost("keyword", { action: "gate", enabled: want }));
    if (data && data.keywords) applyKeywords(data.keywords, kwIsDirty());
    if (!data || data.ok === false) {
      if (els.kwGate) els.kwGate.checked = !want;
      bannerIn(els.kwBanner, "err", (data && data.message) || "分词门槛没有生效");
    } else {
      bannerIn(els.kwBanner, "ok", data.message || "已切换");
    }
  } catch (e) {
    if (els.kwGate) els.kwGate.checked = !want;
    bannerIn(els.kwBanner, "err", "切换失败：" + errText(e));
  }
}

/**
 * 语义兜底的状态与字段（1.9.3）。
 *
 * 三个必须在界面上说清楚的状态：
 *   * 关闭 —— 不调用任何模型；
 *   * 开了但没 key —— 配了也不会生效（最常见的一种「以为接上了」）；
 *   * 就绪 —— 顺便显示密钥掩码，用户才知道「到底填进去没有」。
 *
 * 输入框只在**用户没改过**时被服务端数据覆盖：否则每次刷新都会把正在填的地址冲掉。
 */
function setField(node, value) {
  if (!node) return;
  if (typeof document !== "undefined" && document.activeElement === node) return;
  const v = value === undefined || value === null ? "" : String(value);
  if (node.value !== v) node.value = v;
}

/** 供应商下拉：选项来自服务端预设，选一个就把地址与默认模型填好。 */
function renderLlmProviders(selected) {
  const sel = els.kwLlmProvider;
  const list = (state.keywords && state.keywords.llmProviders) || [];
  if (!sel) return list;
  const want = String(selected || sel.value || "");
  sel.textContent = "";
  list.forEach((p) => {
    const o = document.createElement("option");
    o.value = String((p && p.id) || "");
    o.textContent = String((p && p.name) || (p && p.id) || "");
    sel.appendChild(o);
  });
  if (want && list.some((p) => p && p.id === want)) sel.value = want;
  return list;
}

function findProvider(pid) {
  const list = (state.keywords && state.keywords.llmProviders) || [];
  return list.find((p) => p && p.id === pid) || null;
}

/** 把候选模型灌进 datalist：输入框可以直接选，也能手打别的。 */
function fillModelOptions(names) {
  state.llmModels = Array.isArray(names) ? names.slice() : [];
  const dl = els.kwLlmModels;
  if (!dl) return;
  dl.textContent = "";
  state.llmModels.forEach((n) => {
    const o = document.createElement("option");
    o.value = String(n);
    dl.appendChild(o);
  });
}

/** 「去哪儿申请 Key」那一句（有的供应商不需要，比如本地 Ollama）。 */
function renderLlmKeyLink(p) {
  const a = els.kwLlmKeyLink;
  if (!a) return;
  const url = String((p && p.keyUrl) || "");
  const note = String((p && p.note) || "");
  if (!url) {
    a.textContent = note;
    a.removeAttribute("href");
    a.title = "";
    a.style.display = note ? "" : "none";
    return;
  }
  a.href = url;
  a.textContent = "去申请 Key →";
  a.title = note;
  a.style.display = "";
}

/**
 * 换供应商：只填地址 + 默认模型（+ 候选模型），**不自动保存** —— 用户还要粘 Key，
 * 一起点保存才落盘。选「自定义」时不动已有地址，方便在中转站地址上手改。
 */
function applyLlmProvider(pid) {
  const p = findProvider(pid);
  if (!p) return;
  const base = String(p.baseUrl || "");
  if (base && els.kwLlmBase) els.kwLlmBase.value = base;
  const models = Array.isArray(p.models) ? p.models : [];
  if (models.length && els.kwLlmModel) els.kwLlmModel.value = String(models[0]);
  fillModelOptions(models);
  state.llmDirty = true;
  renderLlmKeyLink(p);
  renderLlmHint();
}

/** 本地推理服务（Ollama / vLLM）不需要 Key —— 判断口径与服务端 needs_key 一致。 */
function isLocalBase(url) {
  const s = String(url || "").trim().toLowerCase();
  return /^https?:\/\/(127\.0\.0\.1|localhost|0\.0\.0\.0|\[::1\]|host\.docker\.internal)/.test(s);
}

function renderLlmHint() {
  const kw = state.keywords || {};
  const llm = kw.llm || {};
  if (els.kwLlm) els.kwLlm.checked = !!llm.enabled;
  // 「规则命中后复核」默认就是开的（服务端 1.9.6）；老数据没有这个字段时按开处理，
  // 否则面板会显示成关，和实际行为对不上。
  if (els.kwLlmReview) els.kwLlmReview.checked = llm.review !== false;
  if (!state.llmDirty) {
    renderLlmProviders(llm.provider);
    setField(els.kwLlmBase, llm.baseUrl || "");
    setField(els.kwLlmModel, llm.model || "");
    setField(els.kwLlmTimeout, llm.timeout || "");
    renderLlmKeyLink(findProvider(llm.provider));
  }
  // 「要不要 Key」看的是**当前输入框里的地址**：刚把供应商换成 Ollama、还没保存时，
  // 也该立刻告诉用户「本地不用填 Key」，而不是等他保存完才改口。
  const baseNow = (els.kwLlmBase && els.kwLlmBase.value) || llm.baseUrl || "";
  const localNow = isLocalBase(baseNow);
  if (els.kwLlmKey) {
    // 密钥永不回填（服务端也只给掩码），只改 placeholder 告诉用户当前状态
    els.kwLlmKey.value = "";
    if (llm.hasKey) {
      els.kwLlmKey.placeholder = `已保存 ${llm.keyMask || "(已设置)"}（留空 = 不修改）`;
    } else if (localNow) {
      els.kwLlmKey.placeholder = "本地服务不用填 Key";
    } else {
      els.kwLlmKey.placeholder = "API Key（还没填）";
    }
  }
  if (!els.kwLlmHint) return;
  let text = "";
  if (!llm.enabled) {
    text = "已关闭：关键词只按本地规则匹配，不调用任何模型。";
  } else if (!llm.ready && !localNow) {
    text = "已开启，但还没填 API Key —— 现在不会调用模型。填上并保存后立刻生效。";
  } else if (!llm.ready && localNow) {
    text = "本地地址不用填 Key —— 点「保存」后生效。";
  } else {
    const key = llm.needsKey === false || localNow ? "本地无需密钥" : `密钥 ${llm.keyMask}`;
    const name = llm.providerName || llm.provider || "";
    const mode = els.kwLlmReview && els.kwLlmReview.checked
      ? "规则没命中时兜底选行，规则命中后再复核一次（模型认为说的不是这件事就不回）"
      : "只在规则没命中时兜底选行；规则命中直接回，不复核";
    text = `已就绪：${name ? name + " / " : ""}${llm.model} @ ${llm.baseUrl}`
      + `（${key}，超时 ${llm.timeout} 秒）。${mode}。判断时带上回答开头作为语境（群号/链接已抹掉）。`;
  }
  els.kwLlmHint.textContent = text;
  els.kwLlmHint.classList.toggle("warn-text", !llm.enabled || (!llm.ready && !localNow));
  renderLlmLog();
}

/** 近 7 天的调用次数：只报数字，明细走 /关键词 记录（避免面板堆一大坨日志）。 */
function renderLlmLog() {
  if (!els.kwLlmLog) return;
  const lg = (state.keywords && state.keywords.llmLog) || {};
  const total = Number(lg.total || 0);
  if (!total) {
    els.kwLlmLog.textContent = "近 7 天还没有调用记录 —— 只有真调用了模型才会记（兜底或复核）。";
    return;
  }
  const p2 = (x) => String(x).padStart(2, "0");
  let last = "";
  if (lg.lastTs) {
    const d = new Date(Number(lg.lastTs) * 1000);
    last = `，最近 ${p2(d.getMonth() + 1)}-${p2(d.getDate())} ${p2(d.getHours())}:${p2(d.getMinutes())}`;
  }
  // 兜底与复核是两件事，别并成一个「命中率」：兜底命中 = 模型帮你找对了行；
  // 拦截 = 模型把规则的回绝了。混着算会让人看不懂这些数字。
  const parts = [`兜底命中 ${lg.hit || 0}`, `未命中 ${lg.miss || 0}`];
  if (lg.review || lg.veto) {
    parts.push(`复核通过 ${lg.review || 0}`, `拦下 ${lg.veto || 0}`);
  }
  if (lg.tested) parts.push(`面板测试 ${lg.tested}`);
  parts.push(`失败 ${lg.error || 0}`);
  els.kwLlmLog.textContent =
    `近 ${lg.days || 7} 天调用 ${total} 次（${parts.join(" / ")}）`
    + last + "。记录保留 7 天，明细：/关键词 记录";
}

/** 面板上「语义兜底」这一组字段的当前值（测试用；不走已保存的配置）。 */
function llmFormBody() {
  const body = {
    baseUrl: (els.kwLlmBase && els.kwLlmBase.value) || "",
    model: (els.kwLlmModel && els.kwLlmModel.value) || "",
  };
  const timeout = (els.kwLlmTimeout && els.kwLlmTimeout.value) || "";
  if (timeout) body.timeout = timeout;
  const key = (els.kwLlmKey && els.kwLlmKey.value) || "";
  if (key.trim()) body.apiKey = key.trim(); // 空 = 用已保存的那个
  return body;
}

async function doKeywordLlmSave() {
  const btn = els.btnKwLlmSave;
  const old = btn ? btn.textContent : "";
  if (btn) {
    btn.disabled = true;
    btn.textContent = "保存中…";
  }
  clearBannerIn(els.kwBanner);
  const body = Object.assign({
    action: "llm_save",
    enabled: !!(els.kwLlm && els.kwLlm.checked),
    review: !!(els.kwLlmReview && els.kwLlmReview.checked),
  }, llmFormBody());
  try {
    const data = unwrap(await bridge.apiPost("keyword", body));
    if (data && data.keywords) {
      state.llmDirty = false;
      applyKeywords(data.keywords, kwIsDirty());
    }
    if (!data || data.ok === false) {
      bannerIn(els.kwBanner, "err", (data && data.message) || "保存失败");
    } else {
      bannerIn(els.kwBanner, "ok", data.message || "已保存");
    }
  } catch (e) {
    bannerIn(els.kwBanner, "err", "保存失败：" + errText(e));
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = old;
    }
  }
}

async function doKeywordLlmClear() {
  if (!window.confirm("清除已保存的 API Key？\n\n清除后语义兜底会停止调用模型（本地关键词规则不受影响）。")) {
    return;
  }
  const btn = els.btnKwLlmClear;
  const old = btn ? btn.textContent : "";
  if (btn) {
    btn.disabled = true;
    btn.textContent = "清除中…";
  }
  try {
    const data = unwrap(await bridge.apiPost("keyword", { action: "llm_save", apiKey: "__clear__" }));
    if (data && data.keywords) {
      state.llmDirty = false;
      applyKeywords(data.keywords, kwIsDirty());
    }
    if (!data || data.ok === false) {
      bannerIn(els.kwBanner, "err", (data && data.message) || "清除失败");
    } else {
      bannerIn(els.kwBanner, "ok", "已清除 API Key");
    }
  } catch (e) {
    bannerIn(els.kwBanner, "err", "清除失败：" + errText(e));
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = old;
    }
  }
}

async function doKeywordLlmTest() {
  const text = (els.kwLlmTestInput && els.kwLlmTestInput.value) || "";
  if (!text.trim()) {
    if (els.kwLlmOut) els.kwLlmOut.textContent = "先输入一句话再测。";
    return;
  }
  const btn = els.btnKwLlmTest;
  const old = btn ? btn.textContent : "";
  if (btn) {
    btn.disabled = true;
    btn.textContent = "请求中…";
  }
  if (els.kwLlmOut) els.kwLlmOut.textContent = "正在请求模型…";
  const body = Object.assign({
    action: "llm_test",
    text,
    review: !!(els.kwLlmReview && els.kwLlmReview.checked),
  }, llmFormBody());
  try {
    const data = unwrap(await bridge.apiPost("keyword", body));
    const res = (data && data.result) || {};
    let out = (data && data.message) || "";
    if (res.understanding) {
      // 模型把这句话还原成了什么问题 —— 判断跑偏时，看这一行就知道它是怎么想的
      out += `\n模型的理解：${res.understanding}`;
    }
    const local = res.local || null;
    const rev = res.review || null;
    if (local && !rev) {
      out += "\n（「规则命中后复核」关着 —— 群里直接回这一行，不调用模型。）";
    } else if (local && rev && rev.keep === false) {
      out += "\n（模型否决了这次命中 —— 群里这一句不回，这就是复核在起作用。）";
    } else if (local && rev && rev.keep === true) {
      out += "\n（模型确认通过 —— 群里会回这一行。）";
    } else if (!local) {
      out += "\n（规则一个都没命中，所以这次测的是「兜底选行」—— 群里也会走到这一步。）";
    }
    if (res.reply) out += `\n\n命中的回答：\n${res.reply}`;
    if (els.kwLlmOut) els.kwLlmOut.textContent = out.trim();
    if (!data || data.ok === false) {
      bannerIn(els.kwBanner, "err", (data && data.message) || "测试失败");
    } else {
      clearBannerIn(els.kwBanner);
    }
  } catch (e) {
    if (els.kwLlmOut) els.kwLlmOut.textContent = "测试失败：" + errText(e);
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = old;
    }
  }
}

async function doKeywordLlmModels() {
  const btn = els.btnKwLlmModels;
  const old = btn ? btn.textContent : "";
  if (btn) {
    btn.disabled = true;
    btn.textContent = "拉取中…";
  }
  if (els.kwLlmOut) els.kwLlmOut.textContent = "正在问接口要模型列表…";
  // 用面板上当前这组参数（地址 / 超时 / 刚粘的 Key），不必先保存
  const body = Object.assign({ action: "llm_models" }, llmFormBody());
  try {
    const data = unwrap(await bridge.apiPost("keyword", body));
    const names = (data && data.models) || [];
    if (names.length) fillModelOptions(names);
    let out = (data && data.message) || "";
    if (names.length) {
      out += "\n\n" + names.slice(0, 30).join("\n");
      if (names.length > 30) out += `\n…（共 ${names.length} 个，输入框里可以直接搜）`;
      out += "\n\n选中一个填进上面的模型框，再点保存。";
    }
    if (els.kwLlmOut) els.kwLlmOut.textContent = out.trim();
    if (!data || data.ok === false) {
      bannerIn(els.kwBanner, "err", (data && data.message) || "拉取失败");
    } else {
      bannerIn(els.kwBanner, "ok", (data && data.message) || "已拉取模型列表");
    }
  } catch (e) {
    if (els.kwLlmOut) els.kwLlmOut.textContent = "拉取失败：" + errText(e);
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = old;
    }
  }
}

function renderKwStatus() {
  if (!els.kwStatus) return;
  const kw = state.keywords || {};
  const n = (kw.items || []).length;
  const probs = kw.problems || [];
  const msgs = [];
  const off = (kw.items || []).filter((it) => it && it.enabled === false).length;
  if (kw.paused && n) {
    msgs.push(`⛔ 已暂停：下面 ${n} 行都不会生效。打开上面的开关即可恢复。`);
  } else if (n && off === n) {
    // 全被关掉和「表是空的」不一样：这里要点名，否则用户会去检查关键词是不是写错了
    msgs.push(`⏸ 全部 ${n} 行都关着 —— 群里说话不会有任何回复。打开要用的那几行即可。`);
  }
  probs.slice(0, 3).forEach((p) => {
    msgs.push(`⚠️ 第 ${p.row} 行${p.why} —— 这一行不会生效。`);
  });
  if (probs.length > 3) msgs.push(`⚠️ 另有 ${probs.length - 3} 行不完整。`);
  els.kwStatus.textContent = msgs.join("\n");
  els.kwStatus.classList.toggle("show", msgs.length > 0);
}

function applyKeywords(data, onlyHeader) {
  if (!data || typeof data !== "object") return;
  state.keywords = {
    enabled: !!data.enabled,
    paused: !!data.paused,
    problems: Array.isArray(data.problems) ? data.problems : [],
    wordGate: data.wordGate !== false,
    segmenter: (data.segmenter && typeof data.segmenter === "object") ? data.segmenter : {},
    llm: (data.llm && typeof data.llm === "object")
      ? data.llm
      : { enabled: false, ready: false, why: "", baseUrl: "", model: "", keyMask: "", timeout: 8 },
    // 供应商预设：服务端是唯一事实来源（地址、默认模型、去哪申请 Key 都在那儿）
    llmProviders: Array.isArray(data.llmProviders) ? data.llmProviders : [],
    llmLog: (data.llmLog && typeof data.llmLog === "object")
      ? data.llmLog
      : { days: 7, total: 0, hit: 0, miss: 0, error: 0, lastTs: 0 },
    cooldown: Number(data.cooldown || 0),
    items: (data.items || []).map((it) => ({
      keywords: String((it && it.keywords) || ""),
      reply: String((it && it.reply) || ""),
      mode: it && it.mode === "all" ? "all" : "any",
      // 行开关（2.0.1）：老服务端没有这个字段时按「启用」显示，别把整表画成灰的
      enabled: !it || it.enabled !== false,
      no: Number((it && it.no) || 0) || 0,
      duplicated: (it && it.duplicated) || [],
      incomplete: !!(it && it.incomplete),
    })),
    enabledRows: Number(data.enabledRows || data.rows || 0),
    disabledRows: Number(data.disabledRows || 0),
    maxRows: data.maxRows || 50,
    maxKeywords: data.maxKeywords || 10,
    maxKeywordLen: data.maxKeywordLen || 30,
    maxReplyLen: data.maxReplyLen || 500,
    platformHint: data.platformHint || "",
  };
  if (els.kwEnabled) els.kwEnabled.checked = !!state.keywords.enabled;
  renderGateHint();
  renderLlmHint();
  if (els.kwPlatformHint) {
    els.kwPlatformHint.textContent = state.keywords.platformHint || "";
    els.kwPlatformHint.classList.toggle("show", !!state.keywords.platformHint);
  }
  renderKwStatus();
  if (onlyHeader) return;
  state.kwDraft = state.keywords.items.map((it) => ({
    keywords: it.keywords,
    reply: it.reply,
    mode: it.mode,
    enabled: it.enabled !== false,
    no: it.no,
  }));
  renderKeywords();
}

function addKeywordRow() {
  const max = state.keywords.maxRows || 50;
  if (state.kwDraft.length >= max) {
    bannerIn(els.kwBanner, "warn", `最多 ${max} 行，请先删掉一些再加。`);
    return;
  }
  clearBannerIn(els.kwBanner);
  state.kwDraft.push({ keywords: "", reply: "", mode: "any", enabled: true });
  renderKeywords();
  const boxes = els.keywords.querySelectorAll ? els.keywords.querySelectorAll("input.kw-keywords") : [];
  const last = boxes[boxes.length - 1];
  if (last && typeof last.focus === "function") last.focus();
}

function reloadKeywords() {
  state.kwDraft = (state.keywords.items || []).map((it) => ({
    keywords: it.keywords,
    reply: it.reply,
    mode: it.mode,
    enabled: it.enabled !== false,
    no: it.no,
  }));
  clearBannerIn(els.kwBanner);
  renderKeywords();
}

/** 保存整张表。`successMsg` 给单行开关用 —— 它要说的不是「已保存 N 行」。
 *
 * ⚠️ 这个函数同时是「保存」按钮的 click 监听器，第一个参数会是 MouseEvent：
 * 只有**字符串**才当提示语用，否则一律用服务端返回的 message。
 */
async function doKeywordSave(successMsg) {
  const okText = typeof successMsg === "string" ? successMsg : "";
  const btn = els.btnKwSave;
  const old = btn.textContent;
  const dupMap = kwDupMap(state.kwDraft);
  const dupWords = Object.keys(dupMap);
  if (dupWords.length) {
    const i = dupMap[dupWords[0]];
    bannerIn(
      els.kwBanner,
      "err",
      `关键词不能重复：第 ${i[0] + 1} 行和第 ${i[1] + 1} 行都有「${dupWords[0]}」。\n` +
        "同一个词挂两个回答，机器不知道该回哪句 —— 合并到同一行再保存。"
    );
    return;
  }
  btn.disabled = true;
  btn.textContent = "保存中…";
  clearBannerIn(els.kwBanner);
  try {
    const items = state.kwDraft.map((r) => ({
      keywords: r.keywords || "",
      reply: r.reply || "",
      mode: r.mode === "all" ? "all" : "any",
      // 行开关必须跟着整表一起提交，否则改一次文字就把关掉的行全放出来了
      enabled: r.enabled !== false,
    }));
    const data = unwrap(await bridge.apiPost("keyword", { action: "save", items }));
    if (data && data.keywords) applyKeywords(data.keywords);
    if (!data || data.ok === false) {
      bannerIn(els.kwBanner, "err", (data && data.message) || "保存没有完成");
    } else {
      bannerIn(els.kwBanner, "ok", okText || data.message || "已保存");
    }
  } catch (e) {
    bannerIn(els.kwBanner, "err", "保存失败：" + errText(e));
  } finally {
    btn.textContent = old;
    updateKeywordDirty(); // 出错时仍保留「有未保存的修改」
  }
}

async function doKeywordToggle() {
  const want = !!(els.kwEnabled && els.kwEnabled.checked);
  clearBannerIn(els.kwBanner);
  try {
    const data = unwrap(await bridge.apiPost("keyword", { action: "toggle", enabled: want }));
    if (data && data.keywords) applyKeywords(data.keywords, kwIsDirty());
    if (!data || data.ok === false) {
      if (els.kwEnabled) els.kwEnabled.checked = !want; // 失败回滚开关，别让人以为开上了
      bannerIn(els.kwBanner, "err", (data && data.message) || "开关没有生效");
    } else {
      bannerIn(els.kwBanner, "ok", data.message || "已切换");
    }
  } catch (e) {
    if (els.kwEnabled) els.kwEnabled.checked = !want;
    bannerIn(els.kwBanner, "err", "切换失败：" + errText(e));
  }
}

async function doKeywordTest() {
  const text = String((els.kwTestInput && els.kwTestInput.value) || "").trim();
  if (!text) {
    bannerIn(els.kwBanner, "warn", "先在上面输入一句话再试。");
    return;
  }
  clearBannerIn(els.kwBanner);
  try {
    const data = unwrap(await bridge.apiPost("keyword", { action: "test", text }));
    if (!data || data.ok === false) {
      bannerIn(els.kwBanner, "err", (data && data.message) || "试不了");
      return;
    }
    const m = data.match;
    if (!m) {
      // 服务端会说清「本来会命中第 N 行，但那一行被禁用了」——比「不会命中」有用得多
      const msg = String(data.message || "");
      els.kwTestOut.textContent = msg && msg !== "这段文字不会命中任何一行"
        ? msg
        : "不会命中任何一行 —— 这句话在群里说，机器人不会回。";
    } else {
      const no = m.no || m.index + 1;
      els.kwTestOut.textContent =
        `命中第 ${no} 行【${m.keywords}】\n\n实际会回复：\n${m.reply}`;
    }
  } catch (e) {
    bannerIn(els.kwBanner, "err", "试不了：" + errText(e));
  }
}

// ---------------------------------------------------------------- 缓存维护（1.6.0）

function cacheRow(kind, name, detail, count) {
  const li = el("li");
  li.appendChild(el("span", "cname", name));
  li.appendChild(el("span", "cnum", detail));
  const btn = el("button", "mini", count ? "清除" : "已空");
  btn.type = "button";
  btn.disabled = !count;
  btn.addEventListener("click", () => doClearCache(kind, btn));
  li.appendChild(btn);
  return li;
}

function renderCache() {
  const c = state.cacheStats || {};
  const profile = c.profile || 0;
  const contest = c.contest || 0;
  const nk = c.nk || 0;
  const prob = c.problemset || 0;
  const total = c.total || 0;
  els.cacheHint.textContent = total
    ? `共 ${total} 条${c.expired ? `（其中已过期 ${c.expired} 条）` : ""}`
    : "目前是空的";

  els.cacheBox.innerHTML = "";
  els.cacheBox.className = "";
  const ul = el("ul", "cache");
  ul.appendChild(
    cacheRow(
      "cf",
      "CF 查询缓存",
      `用户档案 ${profile} 条 · 单场成绩 ${contest} 条`,
      profile + contest
    )
  );
  ul.appendChild(cacheRow("nk", "牛客查询缓存", `用户档案 ${nk} 条`, nk));
  ul.appendChild(
    cacheRow("problemset", "CF 题库映射", `${prob} 条（全局共享，24 小时；清掉要重下题库）`, prob)
  );
  els.cacheBox.appendChild(ul);
  els.cacheBox.appendChild(
    el("div", "label", "赛程缓存（比赛数据）不在这里，清缓存不会动它。")
  );
}

async function doClearCache(kind, btn) {
  const old = btn.textContent;
  btn.disabled = true;
  btn.textContent = "清理中…";
  clearBannerIn(els.cacheBanner);
  try {
    const data = unwrap(await bridge.apiPost("clear-cache", { kind }));
    if (data && data.cache) {
      state.cacheStats = data.cache;
      renderCache();
    }
    if (!data || data.ok === false) {
      bannerIn(els.cacheBanner, "err", (data && data.message) || "清理没有完成");
    } else {
      bannerIn(els.cacheBanner, "ok", data.message || "已清理");
    }
  } catch (e) {
    bannerIn(els.cacheBanner, "err", "清理失败：" + errText(e));
  } finally {
    if (btn.isConnected) {
      btn.disabled = false;
      btn.textContent = old;
    }
  }
}

// ---------------------------------------------------------------- 明细 / 结果

function renderDetail(title, rows) {
  els.sessionsTitle.textContent = title;
  els.sessions.innerHTML = "";
  if (!rows || !rows.length) {
    els.sessions.className = "empty";
    els.sessions.textContent = "（没有明细）";
    return;
  }
  els.sessions.className = "";
  const ul = el("ul", "sessions");
  rows.forEach((r) => {
    const li = el("li");
    li.appendChild(statusTag(r.status, r.label));
    li.appendChild(el("span", "name", nameOf(r.umo)));
    const code = el("span", "umo", r.umo);
    li.appendChild(code);
    ul.appendChild(li);
  });
  els.sessions.appendChild(ul);
}

// ---------------------------------------------------------------- 状态

function renderStatus(data) {
  els.time.textContent = data.dailyTime || "—";
  // 1.7.3：后端已把「已收到」收敛成「当前订阅表中已收到的」；这里再钳一道 0，
  // 就算账本出怪账（比如手工改过 sent_log.json）也不会显示「-1 个待发」。
  const sentN = Math.max(0, Math.min(data.sentToday || 0, data.subs || 0));
  els.subs.textContent = `${sentN} / ${data.subs || 0}`;
  els.sent.textContent = data.subs ? `${data.subs - sentN} 个待发` : "—";
  els.cacheCard.textContent = data.contestCount
    ? `${data.contestCount} 场 · ${fmtTime(data.generatedAt)}`
    : "空（等待抓取）";

  const bits = [];
  if (data.appliedTime && data.appliedTime !== data.dailyTime) {
    bits.push(`已生效时间 ${data.appliedTime}，和当前配置 ${data.dailyTime} 不一致 —— 下一轮会按新时间跑，并把当天记录清零。`);
  }
  if (data.resetOnTimeChange === false) {
    bits.push("「改时间就重置当天记录」已关闭，改了时间不会重复推给已经收到的群。");
  }
  bits.push(
    data.remindMinutes > 0
      ? `赛前提醒：开赛前 ${data.remindMinutes} 分钟`
      : "赛前提醒已关闭"
  );
  els.hint.textContent = bits.join("　·　");
}

async function loadStatus(opts) {
  const o = opts || {};
  if (!o.keepBanner) clearBanner();
  if (!o.keepTargets) {
    els.targets.className = "empty";
    els.targets.textContent = "正在读取…";
  }
  if (!o.keepDetail) {
    els.sessions.className = "empty";
    els.sessions.textContent = "正在读取…";
  }
  try {
    const data = unwrap(await bridge.apiGet("status"));
    if (!data || data.ok === false) {
      banner("err", (data && data.message) || "读取状态失败");
      return null;
    }
    renderStatus(data);

    state.targets = data.targets || [];
    state.reminders = data.reminders || [];
    state.plan = data.plan || {};
    // 会话被退订后，勾选集合里要同步剔掉，免得按钮数着「勾了 2 个」却发不出去
    const alive = new Set(state.targets.map((t) => t.umo));
    Array.from(state.selected).forEach((u) => {
      if (!alive.has(u)) state.selected.delete(u);
    });
    // 选中的比赛如果已经不在计划里（比完/被刷新），重置回「用最上面那场」
    if (state.picked && !state.reminders.some((r) => r.id === state.picked)) {
      state.picked = "";
    }

    renderTargets();
    renderPlan();
    // 1.6.0：缓存维护与名言库都挂在 status 上，一次请求全拿到
    state.cacheStats = data.cache || {};
    renderCache();
    if (data.quotes) applyQuotes(data.quotes);
    // 通知只在「没有未保存的修改」时才用服务器的覆盖 —— 否则点一次「刷新状态」
    // 就把正在编的内容丢了，这种静默丢失比看到旧数据难受得多
    if (data.notices && !noticeIsDirty()) applyNotices(data.notices);
    // 关键词同理：有未保存修改时只同步开关/提示，绝不覆盖正在编的内容
    if (data.keywords) applyKeywords(data.keywords, kwIsDirty());
    if (!o.keepDetail) {
      renderDetail(
        "订阅会话明细",
        (data.sessions || []).map((s) => ({
          umo: s.umo,
          status: s.sentToday ? "sent" : "skipped",
          label: s.sentToday ? "今天已收到日报" : "今天还没发",
        }))
      );
      if (data.sessionsTruncated) {
        els.sessions.appendChild(el("div", "label", "（订阅会话太多，这里只列了一部分）"));
      }
    }
    return data;
  } catch (e) {
    if (!o.keepTargets) els.targets.textContent = "读取失败：" + errText(e);
    if (!o.keepDetail) els.sessions.textContent = "读取失败：" + errText(e);
    return null;
  }
}

// ---------------------------------------------------------------- 动作

async function withBusy(btn, busyText, fn) {
  const old = btn.textContent;
  setBusy(true);
  btn.textContent = busyText;
  try {
    await fn();
  } finally {
    btn.textContent = old;
    setBusy(false);
  }
}

function selectedParams() {
  return { scope: "selected", targets: Array.from(state.selected) };
}

function noSelectionBanner() {
  banner("warn", "还没有勾选任何会话。先在「① 目标会话」里勾上要接收测试消息的群再点 —— 这样才不会打扰其它群。");
}

async function doPush() {
  if (!state.selected.size) {
    noSelectionBanner();
    return;
  }
  await withBusy(els.btnPush, "推送中…", async () => {
    clearBanner();
    try {
      const data = unwrap(await bridge.apiPost("push-test", selectedParams()));
      if (!data || data.ok === false) {
        banner(data && data.needSelection ? "warn" : "err", (data && data.message) || "推送没有完成");
      } else {
        const bad = (data.denied || 0) + (data.failed || 0);
        banner(
          bad ? "warn" : "ok",
          `日报测试完成：${data.message}\n` +
            `本轮只发给你勾选的会话，其它群没有被打扰。` +
            (bad ? "\n未送出的会话见下方明细。" : "") +
            (data.sent ? "\n已送达的会话记为「今天已发」，今天到点后不再重复推送。" : "")
        );
      }
      renderDetail("本次推送明细", (data && data.sessions) || []);
      await loadStatus({ keepBanner: true, keepDetail: true });
    } catch (e) {
      banner("err", "推送失败：" + errText(e));
    }
  });
}

async function doRemind() {
  if (!state.selected.size) {
    noSelectionBanner();
    return;
  }
  await withBusy(els.btnRemind, "推送中…", async () => {
    clearBanner();
    try {
      const params = selectedParams();
      if (state.picked) params.contestId = state.picked;
      const data = unwrap(await bridge.apiPost("remind-test", params));
      if (!data || data.ok === false) {
        banner(data && data.needSelection ? "warn" : "err", (data && data.message) || "提醒测试没有完成");
      } else {
        const bad = (data.denied || 0) + (data.failed || 0);
        const lines = [
          `提醒测试完成：${data.message}`,
          `用的比赛：${data.contestTitle}（${data.contestStart} 开赛，提前 ${data.lead} 分钟提醒）`,
        ];
        if (data.staleContest) {
          lines.push("⚠️ 缓存里没有即将开始的比赛，这条是用最近一场（已开赛）的文案渲染的。");
        }
        lines.push("测试提醒不会记入「已提醒」，不影响当天真正的赛前提醒。");
        if (bad) lines.push("未送出的会话见下方明细。");
        banner(bad ? "warn" : "ok", lines.join("\n"));
      }
      renderDetail("本次提醒测试明细", (data && data.sessions) || []);
      await loadStatus({ keepBanner: true, keepDetail: true });
    } catch (e) {
      banner("err", "提醒测试失败：" + errText(e));
    }
  });
}

async function doReset() {
  await withBusy(els.btnReset, "重置中…", async () => {
    clearBanner();
    try {
      const data = unwrap(await bridge.apiPost("reset-sent", {}));
      if (!data || data.ok === false) {
        banner("err", (data && data.message) || "重置失败");
        return;
      }
      banner(
        "ok",
        data.message + "\n没到推送时间就不会自动推；已经过了时间的话，30 秒内会自动补跑一轮，" +
          "也可以直接点「立即推送日报测试」。"
      );
      await loadStatus({ keepBanner: true });
    } catch (e) {
      banner("err", "重置失败：" + errText(e));
    }
  });
}

function selectAll(pred) {
  state.selected = new Set(
    state.targets.filter((t) => (pred ? pred(t) : true)).map((t) => t.umo)
  );
  renderTargets();
}

(async function init() {
  if (!bridge || typeof bridge.apiGet !== "function") {
    banner(
      "err",
      "没有检测到 Dashboard 的插件视图环境，面板无法调用后端接口。\n" +
        "请从 AstrBot WebUI 的「插件」→「竞赛日报」→「推送测试」打开本页面；" +
        "或者直接在群里 @机器人 发 /推送测试、/提醒测试、/清缓存 cf。"
    );
    els.sessions.textContent = "（不可用）";
    els.targets.textContent = "（不可用）";
    els.plan.textContent = "（不可用）";
    els.quotes.textContent = "（不可用）";
    els.cacheBox.textContent = "（不可用）";
    els.notices.textContent = "（不可用）";
    els.noticePreview.textContent = "（不可用）";
    els.keywords.textContent = "（不可用）";
    els.kwTestOut.textContent = "（不可用）";
    if (els.kwLlmOut) els.kwLlmOut.textContent = "（不可用）";
    [els.btnPush, els.btnRemind, els.btnReset, els.btnRefresh,
     els.btnAll, els.btnNone, els.btnUnread, els.btnQuoteAdd,
     els.btnQuoteReset, els.btnOnlyBlocked,
     els.btnNoticeAdd, els.btnNoticeReload, els.btnNoticeSave,
     els.btnKwAdd, els.btnKwReload, els.btnKwSave, els.btnKwTest,
     els.btnKwLlmSave, els.btnKwLlmClear, els.btnKwLlmTest, els.btnKwLlmModels,
     els.kwEnabled, els.kwLlm, els.kwLlmProvider].forEach((b) => {
      if (b) b.disabled = true;
    });
    return;
  }
  try {
    await bridge.ready(); // 拿初始上下文（插件名 / 主题 / 语言）；失败也继续，后面调用会给出真实错误
  } catch (e) {
    /* 忽略：AstrBot 会把主题写进 <html data-theme>，不依赖这里 */
  }
  els.btnPush.addEventListener("click", doPush);
  els.btnRemind.addEventListener("click", doRemind);
  els.btnReset.addEventListener("click", doReset);
  els.btnRefresh.addEventListener("click", () => loadStatus());
  els.btnAll.addEventListener("click", () => selectAll());
  els.btnNone.addEventListener("click", () => selectAll(() => false));
  els.btnUnread.addEventListener("click", () => selectAll((t) => !t.sentToday));
  // 名言库：筛选（纯前端过滤，不再打服务端）与新增
  els.quoteCat.addEventListener("change", () => {
    state.qFilter.cat = els.quoteCat.value || "";
    renderQuotes();
  });
  els.quoteSearch.addEventListener("input", () => {
    state.qFilter.kw = els.quoteSearch.value || "";
    renderQuotes();
  });
  els.btnOnlyBlocked.addEventListener("click", () => {
    state.qFilter.onlyBlocked = !state.qFilter.onlyBlocked;
    renderQuotes();
  });
  els.btnQuoteReset.addEventListener("click", () => {
    state.qFilter = { cat: "", kw: "", onlyBlocked: false };
    els.quoteSearch.value = "";
    els.quoteCat.value = "";
    renderQuotes();
  });
  els.btnQuoteAdd.addEventListener("click", doQuoteAdd);
  // 附加通知：加一条 / 撤销修改 / 保存（日期在行内用日历选，不在这里批量改）
  els.btnNoticeAdd.addEventListener("click", addNoticeRow);
  els.btnNoticeReload.addEventListener("click", reloadNotices);
  els.btnNoticeSave.addEventListener("click", doNoticeSave);
  // 关键词回复（1.9.0）
  if (els.btnKwAdd) els.btnKwAdd.addEventListener("click", addKeywordRow);
  if (els.btnKwReload) els.btnKwReload.addEventListener("click", reloadKeywords);
  if (els.btnKwSave) els.btnKwSave.addEventListener("click", doKeywordSave);
  if (els.btnKwTest) els.btnKwTest.addEventListener("click", doKeywordTest);
  if (els.kwEnabled) els.kwEnabled.addEventListener("change", doKeywordToggle);
  if (els.kwGate) els.kwGate.addEventListener("change", doKeywordGate);
  // 语义层（1.9.3 / 1.9.6）：两个开关都直接落盘（与其他开关一致），字段改动用「保存」
  if (els.kwLlm) els.kwLlm.addEventListener("change", doKeywordLlmSave);
  if (els.kwLlmReview) els.kwLlmReview.addEventListener("change", doKeywordLlmSave);
  if (els.kwLlmProvider) {
    els.kwLlmProvider.addEventListener("change", () => applyLlmProvider(els.kwLlmProvider.value));
  }
  if (els.btnKwLlmModels) els.btnKwLlmModels.addEventListener("click", doKeywordLlmModels);
  // 手改过就别让轮询把正在填的内容冲掉（否则换完供应商、还没保存就被覆盖回去）
  [els.kwLlmBase, els.kwLlmModel, els.kwLlmTimeout].forEach((n) => {
    if (n) n.addEventListener("input", () => { state.llmDirty = true; });
  });
  if (els.btnKwLlmSave) els.btnKwLlmSave.addEventListener("click", doKeywordLlmSave);
  if (els.btnKwLlmClear) els.btnKwLlmClear.addEventListener("click", doKeywordLlmClear);
  if (els.btnKwLlmTest) els.btnKwLlmTest.addEventListener("click", doKeywordLlmTest);
  [els.kwLlmBase, els.kwLlmModel, els.kwLlmTimeout, els.kwLlmKey].forEach((box) => {
    if (box) box.addEventListener("input", () => { state.llmDirty = true; });
  });
  if (els.kwLlmTestInput) {
    els.kwLlmTestInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        doKeywordLlmTest();
      }
    });
  }
  if (els.kwTestInput) {
    els.kwTestInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        doKeywordTest();
      }
    });
  }
  [els.quoteNewText, els.quoteNewBy].forEach((box) => {
    box.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        doQuoteAdd();
      }
    });
  });
  syncButtons();
  renderNotices(); // 先渲染一个空壳，loadStatus 拿到数据后会覆盖（没拿到也还能「加一条」）
  await loadStatus();
})();
