"use strict";

const $ = (id) => document.getElementById(id);
const form = $("setup-form");
const requirements = $("requirements");
const startButton = $("start");

const STATUS = { passed: "通过", failed: "未通过", error: "执行异常", not_run: "未执行" };
const STATUS_ICON = { passed: "check", failed: "x", error: "alert", not_run: "dash" };
const STAGES = { observe: "观察页面", explore: "探索控件", plan: "生成计划", execute: "执行验收", report: "归档证据" };
const STAGE_STATUS = { pending: "等待", active: "进行中", done: "完成", skipped: "跳过", error: "停止" };
const MODES = { demo: "看板验收", audit: "项目验收", plan: "计划预览", replay: "计划复验" };
const BOOLEAN_TEXT = {
  assert_visible: ["不可见", "可见"], assert_checked: ["未勾选", "已勾选"], assert_enabled: ["不可用", "可用"],
};
const RUN_ID = /^\d{8}T\d{6}-[0-9a-f]{10}$/;
const ICONS = {
  check: "M5 12.5l4.5 4.5L19 7.5",
  x: "M7 7l10 10M17 7L7 17",
  alert: "M12 7v6.5M12 17.2h.01",
  dash: "M7.5 12h9",
  play: "M8.5 6.2v11.6L18 12z",
  replay: "M4.5 12a7.5 7.5 0 1 0 2.2-5.3M4.5 4.5v3.8h3.8",
  external: "M13.5 5.5h5v5M18.5 5.5l-7 7M17 13.5v4a1 1 0 0 1-1 1H6.5a1 1 0 0 1-1-1V8a1 1 0 0 1 1-1h4",
  download: "M12 4.5v10M7.5 10.5 12 15l4.5-4.5M5.5 19h13",
  file: "M14 3.5H7.5a1 1 0 0 0-1 1v15a1 1 0 0 0 1 1h9a1 1 0 0 0 1-1V7zM14 3.5V7h3.5M9.5 12h5M9.5 15.5h5",
  image: "M5 5.5h14v13H5zM5 15l4-4 3.5 3.5 2.5-2.5 4 4",
  chevron: "M9.5 6.5 15 12l-5.5 5.5",
  clipboard: "M9 4.5h6v2.5H9zM15 5.5h2.5a1 1 0 0 1 1 1V19a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1V6.5a1 1 0 0 1 1-1H9M9 13.5l2 2 4-4.5",
};

let config = null;
let mode = "demo";
let current = null;
let rendered = "";
let expanded = new Map();
let timer = 0;
let generation = 0;
let submitting = false;

const running = (record) => Boolean(record) && ["queued", "running"].includes(record.state);
const variantName = (v) => ({broken:"交付版",fixed:"修复版",counter:"计数注错版",normal:"TodoMVC 原版"})[v];
const runTitle = (record) => (record.mode === "demo" && record.variant === "counter" ? "漏检实验" : MODES[record.mode]) + (record.variant ? " · " + variantName(record.variant) : "");
const artifact = (record, path) => "/api/runs/" + record.id + "/files/" + path;
const caseCount = (summary) => Object.values(summary).reduce((sum, value) => sum + value, 0);

function h(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false));
  return node;
}

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", ICONS[name]);
  svg.append(path);
  return svg;
}

const spinner = () => h("span", { class: "spinner", "aria-hidden": "true" });

function link(text, href, iconName, { newTab = true, className = "button" } = {}) {
  return h("a", { class: className, href, target: newTab ? "_blank" : null, rel: newTab ? "noopener" : null },
    iconName && icon(iconName), text);
}

function actionButton(text, onclick, iconName, className = "button") {
  return h("button", { type: "button", class: className, onclick }, iconName && icon(iconName), text);
}

function stateLabel(record) {
  if (record.state === "queued") return "排队中";
  if (record.state === "running") return "执行中";
  if (record.state === "planned") return "待审阅";
  if (record.state === "cancelled") return "已取消";
  if (record.state === "timeout") return "已超时";
  return STATUS[record.verdict] || "未执行";
}

function toneOf(record) {
  if (running(record) || record.state === "planned") return "plan";
  if (record.state === "timeout") return "error";
  return record.verdict;
}

function formatTime(iso) {
  if (!iso) return "—";
  const date = new Date(iso);
  const time = date.toLocaleTimeString("zh-CN", { hour12: false, hour: "2-digit", minute: "2-digit" });
  if (date.toDateString() === new Date().toDateString()) return "今天 " + time;
  return `${date.getMonth() + 1}月${date.getDate()}日 ${time}`;
}

function describe(op, value) {
  if (value === null || value === undefined) return "—";
  if (typeof value === "boolean") return BOOLEAN_TEXT[op]?.[Number(value)] ?? (value ? "是" : "否");
  if (op === "assert_count" && typeof value === "number") return value + " 个";
  const text = String(value);
  if (!text) return "〈空文本〉";
  if (!text.trim()) return `〈${text.length} 个空白字符〉`;
  return text;
}

function selectorText(selector) {
  if (selector.by === "role") return `${selector.value}「${selector.name}」`;
  if (selector.by === "text") return `文本「${selector.value}」`;
  if (selector.by === "label") return `标签「${selector.value}」`;
  if (selector.by === "placeholder") return `占位「${selector.value}」`;
  return selector.value;
}

function describeLocator(locator) {
  let text = selectorText(locator.selector) + (locator.has_text ? `（含「${locator.has_text}」）` : "");
  if (!locator.within) return text;
  const scope = selectorText(locator.within) + (locator.within_text ? `（含「${locator.within_text}」）` : "");
  return scope + " › " + text;
}

async function api(path, body) {
  const options = body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Acceptance-Token": config.token },
    body: JSON.stringify(body),
  };
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || "请求失败，请稍后重试");
  return data;
}

/* Setup form */

function showError(message = "") {
  $("form-error").hidden = !message;
  $("form-error").replaceChildren(...(message ? [icon("alert"), h("span", { text: message })] : []));
}

function activeVariant() {
  return form.querySelector("input[name=variant]:checked").value;
}

function requirementLines() {
  return requirements.value.split(/\r?\n/).filter((line) => line.trim()).length;
}

function updateControls() {
  const lines = requirementLines();
  const counter = $("requirement-count");
  counter.textContent = lines + " / 12 条";
  counter.classList.toggle("over", lines > 12);

  let blocker = "";
  if (!config) blocker = "正在连接工作台";
  else if (mode === "custom") {
    if (!config.model_ready) blocker = "配置规划模型后可用";
    else if (!$("base-url").value.trim()) blocker = "填写项目地址";
    else if (lines < 1) blocker = "至少填写一条需求";
    else if (lines > 12) blocker = "需求最多 12 条";
  }
  const busy = submitting || running(current);
  $("counter-lab").disabled = busy || !config;
  startButton.disabled = Boolean(blocker) || busy;
  if (busy) startButton.replaceChildren(spinner(), submitting ? "正在提交" : "验收进行中");
  else if (mode === "demo") startButton.replaceChildren(icon("play"), "开始验收");
  else startButton.replaceChildren("生成验收计划");
  $("form-note").textContent = blocker || (busy ? "当前任务结束后可以开始新的验收"
    : mode === "demo" ? "使用预置计划，无需配置模型" : "先生成计划供你审阅，确认后再执行");
}

function setMode(nextMode) {
  mode = nextMode;
  const demo = mode === "demo";
  for (const [tab, selected] of [[$("demo-tab"), demo], [$("custom-tab"), !demo]]) {
    tab.setAttribute("aria-selected", String(selected));
    tab.tabIndex = selected ? 0 : -1;
  }
  $("demo-fields").hidden = !demo;
  $("custom-fields").hidden = demo;
  showError();
  updateControls();
}

function updateDemoLink() {
  if (config) $("open-demo").href = config.demo_url + "/" + activeVariant();
}

function renderModelState() {
  const chip = $("model-chip");
  chip.hidden = false;
  chip.className = "chip " + (config.model_ready ? "tone-passed" : "tone-not_run");
  chip.textContent = config.model_ready ? "规划模型已配置" : "规划模型未配置";
  chip.title = config.model_ready ? "自定义项目可以生成验收计划" : config.model_error || "内置看板无需模型即可运行";
  const warning = $("model-warning");
  warning.hidden = config.model_ready;
  if (!config.model_ready) {
    warning.replaceChildren(icon("alert"), h("span", {
      text: config.model_error || "尚未配置规划模型。运行 setup-model.cmd 或 configure-deepseek.cmd 后刷新此页。",
    }));
  }
}

/* Result panel */

function renderHeader(record) {
  $("result-title").textContent = record ? runTitle(record) : "执行与结果";
  $("cancel").hidden = !running(record);
  if (!record) {
    $("result-subtitle").textContent = "开始验收或打开一条运行记录后，结果会显示在这里。";
    return;
  }
  const parts = [];
  if (!record.variant) parts.push(record.target.base_url + record.target.start_path);
  parts.push(formatTime(record.queued_at));
  if (!running(record)) parts.push(record.elapsed_seconds.toFixed(1) + " 秒");
  const tokens = record.model_calls.filter((call) => call.tokens !== null);
  if (record.model_calls.length) {
    parts.push("模型 " + record.model_calls.length + " 次" + (tokens.length
      ? " · " + tokens.reduce((sum, call) => sum + call.tokens, 0).toLocaleString() + " Token" : ""));
  }
  $("result-subtitle").textContent = parts.join(" · ");
}

function renderEmpty() {
  return h("div", { class: "empty" },
    h("span", { class: "empty-icon" }, icon("clipboard")),
    h("h3", { text: "开始一次验收" }),
    h("p", { text: "第一次使用可以直接验收内置看板。交付版有一处预置缺陷，复验修复版后应全部通过。" }),
    h("ol", { class: "guide" },
      h("li", {}, h("strong", { text: "选择对象" }), "内置任务看板，或在本机启动的项目"),
      h("li", {}, h("strong", { text: "确认需求" }), "每条中文需求生成一个用例"),
      h("li", {}, h("strong", { text: "核对证据" }), "逐步结果、截图、轨迹和报告")));
}

function renderProgress(record) {
  const steps = Object.entries(STAGES).map(([key, name], index) => {
    const stage = record.stages[key] || { status: "pending", detail: "" };
    const marker = { done: icon("check"), skipped: icon("dash"), error: icon("x"), active: spinner() }[stage.status]
      || String(index + 1);
    return h("li", { class: stage.status, title: stage.detail || STAGE_STATUS[stage.status],
      "aria-label": name + "，" + STAGE_STATUS[stage.status] },
    h("span", { class: "dot", "aria-hidden": "true" }, marker), h("span", { text: name }));
  });
  const active = Object.values(record.stages).find((stage) => stage.status === "active");
  return h("div", { class: "progress" },
    h("ol", { class: "stepper", "aria-label": "运行进度" }, steps),
    h("p", { class: "progress-detail" }, spinner(),
      active?.detail || (record.state === "queued" ? "排队中，等待浏览器启动" : "正在准备浏览器")));
}

function renderVerdict(record) {
  const total = record.cases.length;
  const summary = record.summary;
  if (record.state === "planned") {
    const steps = record.cases.reduce((sum, item) => sum + item.steps.length, 0);
    return h("div", { class: "verdict tone-plan" }, h("div", { class: "verdict-main" },
      h("span", { class: "verdict-icon" }, icon("file")),
      h("div", { class: "verdict-text" },
        h("strong", { class: "verdict-title", text: "计划待审阅" }),
        h("span", { class: "verdict-desc", text: `${total} 条需求，共 ${steps} 个步骤。核对下方步骤后再执行。` }))));
  }
  const tone = toneOf(record);
  let description = record.message;
  if (record.state === "completed") {
    description = `${total} 条需求中 ${summary.passed} 条通过` + ["failed", "error", "not_run"]
      .filter((key) => summary[key]).map((key) => `，${summary[key]} 条${STATUS[key]}`).join("");
  }
  if (record.review?.findings.length && record.verdict === "passed")
    description += "。仍有 " + record.review.findings.length + " 项断言风险待核对";
  const meter = h("div", { class: "meter", role: "img",
    "aria-label": Object.entries(STATUS).map(([key, name]) => name + " " + summary[key]).join("，") });
  for (const key of Object.keys(STATUS)) {
    if (!summary[key]) continue;
    const segment = h("span", { class: "tone-" + key, title: STATUS[key] + " " + summary[key] });
    segment.style.flexGrow = summary[key];
    meter.append(segment);
  }
  return h("div", { class: "verdict tone-" + tone },
    h("div", { class: "verdict-main" },
      h("span", { class: "verdict-icon" }, icon(STATUS_ICON[tone] || "alert")),
      h("div", { class: "verdict-text" },
        h("strong", { class: "verdict-title", text: stateLabel(record) }),
        description && h("span", { class: "verdict-desc", text: description })),
      h("span", { class: "verdict-score" }, h("b", { text: String(summary.passed) }), " / " + total + " 通过")),
    meter,
    h("ul", { class: "legend" }, Object.entries(STATUS).map(([key, name]) => h("li", {
      class: "tone-" + key + (summary[key] ? "" : " zero"),
    }, name, h("b", { text: String(summary[key]) })))));
}

function renderComparison(record, source) {
  if (source?.state === "planned" && source.plan_sha256 === record.plan_sha256)
    return h("div",{class:"compare",text:"按已确认的计划执行 · SHA-256 一致"});
  if (!source?.plan_sha256 || source.plan_sha256 !== record.plan_sha256) return null;
  const before = new Map(source.cases.map((item) => [item.id, item.status]));
  const changes = record.cases.filter((item) => before.has(item.id) && before.get(item.id) !== item.status);
  const origin = h("a", { href: "#" + source.id, onclick: (event) => { event.preventDefault(); openRun(source.id); } },
    source.variant ? variantName(source.variant) : "上一轮");
  return h("div", { class: "compare" }, icon("replay"), h("span", {}, "复验自", origin, "，使用同一份计划"),
    changes.length ? changes.map((item) => h("span", { class: "change" },
      h("b", { text: item.id }),
      h("span", { class: "t tone-" + before.get(item.id), text: STATUS[before.get(item.id)] }), "→",
      h("span", { class: "t tone-" + item.status, text: STATUS[item.status] })))
      : h("span", { class: "change", text: "结果与上一轮一致" }));
}

function renderActions(record) {
  const items = [];
  if (record.plan_sha256) {
    const planned = record.state === "planned";
    const toFixed = record.variant === "broken" && !planned;
    if (record.variant === "counter" && !planned)
      items.push(actionButton("在原版复验", () => replay(record, {variant:"normal"}), "replay", "button primary"));
    const label = planned ? "执行此计划" : toFixed ? "在修复版复验" : "原样复验";
    const style = planned || toFixed || record.verdict !== "passed" ? "button primary" : "button";
    items.push(actionButton(label, () => replay(record, toFixed ? { variant: "fixed" } : {}),
      planned ? "play" : "replay", style));
  }
  const archived = record.stages.report.status === "done";
  if (archived && record.review && (record.summary.failed || record.summary.error)) {
    const issue = link("导出缺陷单", artifact(record, "issues.md"), "download", {newTab:false});
    issue.download = "issue-" + record.id + ".md";
    items.push(issue);
  }
  if (archived) items.push(link("查看报告", artifact(record, "report.html"), "external"));
  if (record.plan_sha256) items.push(link("验收计划", artifact(record, "plan.json"), "file"));
  if (archived) items.push(link("下载证据包", "/api/runs/" + record.id + "/bundle", "download", { newTab: false }));
  return items.length ? h("div", { class: "actions" }, items) : null;
}

function stepValues(step) {
  const pair = (key, value) => h("span", {}, key, h("b", { text: value }));
  if (step.op.startsWith("assert_")) {
    return [
      pair((step.attribute ? step.attribute + " " : "") + "预期", describe(step.op, step.expected)),
      step.actual !== null && pair("实测", describe(step.op, step.actual)),
    ];
  }
  if (step.op === "fill") return [pair("输入", describe(step.op, step.expected))];
  if (step.op === "select") return [pair("选择", describe(step.op, step.expected))];
  if (step.op === "press") return [pair("按键", describe(step.op, step.expected))];
  if (step.op === "reload" && step.actual) return [h("span", { text: step.actual })];
  return [];
}

function renderFailure(record, entry) {
  const index = entry.steps.findIndex((step) => step.status === "failed" || step.status === "error");
  if (index < 0) return null;
  const step = entry.steps[index];
  const rows = [];
  if (step.op.startsWith("assert_")) {
    rows.push(h("dt", { text: "预期" }), h("dd", { text: describe(step.op, step.expected) }));
    if (step.actual !== null) rows.push(h("dt", { text: "实测" }), h("dd", { class: "bad", text: describe(step.op, step.actual) }));
  } else if (step.expected !== null) {
    rows.push(h("dt", { text: "输入" }), h("dd", { text: describe(step.op, step.expected) }));
  }
  if (step.message) rows.push(h("dt", { text: "说明" }), h("dd", { text: step.message }));
  const shot = step.screenshot && h("a", {
    class: "shot", href: artifact(record, step.screenshot), target: "_blank", rel: "noopener", title: "查看完整截图",
  }, h("img", { src: artifact(record, step.screenshot), alt: `${entry.id} 第 ${index + 1} 步截图`, loading: "lazy" }));
  return h("div", { class: "failure tone-" + step.status },
    h("div", {},
      h("h4", { text: `第 ${index + 1} 步 · ${step.label}${step.status === "error" ? "无法完成" : "未满足"}` }),
      step.locator && h("code", { class: "target", text: describeLocator(step.locator) }),
      h("dl", { class: "kv" }, rows)),
    shot);
}

function renderSteps(record, entry, planned) {
  return h("ol", { class: "steps" }, entry.steps.map((step, index) => {
    const tone = planned ? "plan" : step.status;
    const side = h("span", { class: "step-side" });
    if (!planned && step.status !== "not_run") {
      side.append(h("span", { title: STATUS[step.status], "aria-label": STATUS[step.status] }, icon(STATUS_ICON[step.status])));
    }
    if (step.screenshot) {
      side.append(h("a", { href: artifact(record, step.screenshot), target: "_blank", rel: "noopener",
        title: "查看截图", "aria-label": `第 ${index + 1} 步截图` }, icon("image")));
    }
    return h("li", { class: "step tone-" + tone },
      h("span", { class: "step-no", text: String(index + 1) }),
      h("div", { class: "step-main" },
        h("div", { class: "step-line" }, h("span", { class: "step-title", text: step.label }),
          step.locator && h("code", { class: "target", text: describeLocator(step.locator) })),
        h("div", { class: "step-values" }, stepValues(step)),
        !planned && stepCompare(record, step),
        step.message && step.status !== "passed" && h("div", { class: "step-msg", text: step.message })),
      side);
  }));
}

function renderCase(record, entry, { live, planned, activeId }) {
  const active = entry.id === activeId;
  const box = h("details", { class: "case tone-" + entry.status + (active ? " is-active" : "") });
  const defaultOpen = planned || active || entry.status === "failed" || entry.status === "error";
  box.open = expanded.has(entry.id) ? expanded.get(entry.id) : defaultOpen;
  const label = planned ? entry.steps.length + " 步" : active ? "执行中"
    : live && entry.status === "not_run" ? "等待" : STATUS[entry.status];
  const marker = active ? h("span", { class: "status-icon tone-plan" }, spinner())
    : h("span", { class: "status-icon" + (planned ? " tone-plan" : "") }, icon(planned ? "file" : STATUS_ICON[entry.status]));
  const summary = h("summary", { onclick: () => expanded.set(entry.id, !box.open) },
    marker, h("span", { class: "case-id", text: entry.id }), h("span", { class: "case-text", text: entry.text }),
    h("span", { class: "case-status" + (planned || active ? " tone-plan" : ""), text: label }), icon("chevron"));

  const body = h("div", { class: "case-body" });
  const failure = !live && renderFailure(record, entry);
  if (failure) body.append(failure);
  else if (entry.message && entry.status === "error") {
    body.append(h("div", { class: "callout tone-error" }, icon("alert"), h("span", { text: entry.message })));
  }
  if (entry.steps.length) body.append(renderSteps(record, entry, planned));
  else if (!entry.message) body.append(h("p", { class: "hint", text: "生成计划后显示步骤" }));
  if (entry.trace) {
    body.append(h("div", { class: "case-foot" },
      link("下载执行轨迹（Playwright Trace）", artifact(record, entry.trace), "download", { newTab: false, className: "text-link" })));
  }
  box.append(summary, body);
  return box;
}

function renderCases(record) {
  const live = running(record);
  const planned = record.state === "planned";
  const execute = record.stages.execute;
  const activeId = live && execute?.status === "active" ? /R\d+/.exec(execute.detail)?.[0] : null;
  return [
    h("h3", { class: "section-title" }, planned ? "验收计划" : "逐条结果", h("span", { text: record.cases.length + " 条需求" })),
    h("div", { class: "cases" }, record.cases.map((entry) => renderCase(record, entry, { live, planned, activeId }))),
  ];
}

function renderDetails(record) {
  const rows = [
    ["运行编号", h("span", { class: "mono", text: record.id })],
    ["目标页面", record.target.base_url + record.target.start_path],
    record.source_id && ["复验来源", h("a", { href: "#" + record.source_id, class: "mono",
      onclick: (event) => { event.preventDefault(); openRun(record.source_id); } }, record.source_id)],
    record.plan_sha256 && ["计划 SHA-256", h("span", { class: "mono", text: record.plan_sha256 })],
    ["开始时间", new Date(record.queued_at).toLocaleString("zh-CN", { hour12: false })],
    record.finished_at && ["结束时间", new Date(record.finished_at).toLocaleString("zh-CN", { hour12: false })],
  ].filter(Boolean);
  const toneOfStage = { done: "passed", error: "failed", active: "plan", skipped: "not_run", pending: "not_run" };
  const calls = record.model_calls.length > 0 && h("table", { class: "calls" },
    h("thead", {}, h("tr", {}, ["阶段", "状态", "Token", "耗时"].map((name) => h("th", { text: name })))),
    h("tbody", {}, record.model_calls.map((call) => h("tr", {},
      h("td", { text: call.phase }), h("td", { text: call.status }),
      h("td", { text: call.tokens === null ? "—" : call.tokens.toLocaleString() }),
      h("td", { text: call.seconds === undefined ? "—" : call.seconds + " 秒" })))));
  return h("details", { class: "run-details" },
    h("summary", {}, icon("chevron"), "运行详情"),
    h("dl", { class: "kv" }, rows.map(([key, value]) => [h("dt", { text: key }), h("dd", {}, value)])),
    h("h4", { text: "流程" }),
    h("ul", { class: "stage-list" }, Object.entries(STAGES).map(([key, name]) => {
      const stage = record.stages[key];
      return h("li", { class: "tone-" + toneOfStage[stage.status] },
        h("span", { class: "h-dot" }), h("span", { text: name }),
        h("span", { text: STAGE_STATUS[stage.status] }), h("span", { text: stage.detail || "" }));
    })),
    calls && h("h4", { text: "模型调用" }), calls);
}

function render(record, source = null) {
  renderHeader(record);
  const output = $("run-output");
  if (!record) output.replaceChildren(renderEmpty());
  else if (running(record)) output.replaceChildren(...[renderProgress(record), liveView(record), ...renderCases(record)].filter(Boolean));
  else {
    output.replaceChildren(...[
      renderVerdict(record), renderComparison(record, source), renderActions(record), ...reviewPanel(record), ...renderCases(record),
      renderDetails(record),
    ].filter(Boolean));
  }
}

/* Runs and history */

function markHistory() {
  for (const item of document.querySelectorAll(".history-item")) {
    item.setAttribute("aria-current", String(item.dataset.id === current?.id));
  }
}

function scoreText(record) {
  if (running(record)) return "进行中";
  if (record.state === "planned") return record.summary.not_run + " 条需求待执行";
  return `${record.summary.passed}/${caseCount(record.summary)} 通过`;
}

async function refreshHistory() {
  const list = $("history-list");
  try {
    const records = await api("/api/runs");
    $("history-count").textContent = records.length ? "最近 " + records.length + " 次" : "";
    const rows = records.map((record) => h("li", {}, h("button", {
      type: "button", class: "history-item tone-" + toneOf(record), "data-id": record.id,
      onclick: () => openRun(record.id),
    },
    h("span", { class: "h-dot", "aria-hidden": "true" }),
    h("span", { class: "h-main" },
      h("strong", { text: runTitle(record) }),
      h("small", { text: formatTime(record.queued_at) + " · " + scoreText(record) })),
    h("span", { class: "h-status", text: stateLabel(record) }))));
    list.replaceChildren(...(rows.length ? rows : [h("li", { class: "hint", text: "还没有运行记录" })]));
    markHistory();
    return records;
  } catch {
    list.replaceChildren(h("li", { class: "hint", text: "暂时无法读取运行记录" }));
    return null;
  }
}

async function showRun(record, session) {
  if (session !== generation) return;
  current = record;
  const snapshot = JSON.stringify(record);
  if (snapshot !== rendered) {
    let source = null;
    if (!running(record) && record.source_id) {
      source = await api("/api/runs/" + record.source_id).catch(() => null);
      if (session !== generation) return;
    }
    render(record, source);
    rendered = snapshot;
  }
  updateControls();
  markHistory();
  if (!running(record)) {
    refreshHistory();
    return;
  }
  timer = setTimeout(async () => {
    try {
      await showRun(await api("/api/runs/" + record.id), session);
    } catch (error) {
      if (session === generation) showError(error.message);
    }
  }, 650);
}

async function selectRun(runId, record = null) {
  const session = ++generation;
  clearTimeout(timer);
  if (current?.id !== runId) {
    expanded = new Map();
    rendered = "";
  }
  history.replaceState(null, "", "#" + runId);
  try {
    await showRun(record || await api("/api/runs/" + runId), session);
  } catch (error) {
    if (session === generation) showError(error.message);
  }
}

function revealResult() {
  const top = $("result").getBoundingClientRect().top;
  if (top < 56 || top > window.innerHeight * 0.6) {
    $("result").scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }
}

function openRun(runId) {
  showError();
  selectRun(runId);
  revealResult();
}

async function submit(path, body) {
  if (submitting) return;
  submitting = true;
  showError();
  updateControls();
  try {
    const record = await api(path, body);
    submitting = false;
    refreshHistory();
    revealResult();
    await selectRun(record.id, record);
  } catch (error) {
    showError(error.message);
  } finally {
    submitting = false;
    updateControls();
  }
}

function replay(record, options) {
  submit("/api/runs/" + record.id + "/replay", options);
}

/* Events */

$("counter-lab").addEventListener("click", () => submit("/api/runs", {mode:"counter"}));
$("demo-tab").addEventListener("click", () => setMode("demo"));
$("custom-tab").addEventListener("click", () => setMode("custom"));
for (const [tab, other] of [[$("demo-tab"), $("custom-tab")], [$("custom-tab"), $("demo-tab")]]) {
  tab.addEventListener("keydown", (event) => {
    if (["ArrowLeft", "ArrowRight"].includes(event.key)) {
      event.preventDefault();
      other.focus();
      other.click();
    }
  });
}
form.addEventListener("change", updateDemoLink);
requirements.addEventListener("input", updateControls);
$("base-url").addEventListener("input", updateControls);
form.addEventListener("submit", (event) => {
  event.preventDefault();
  if (startButton.disabled) return;
  const body = mode === "demo" ? { mode: "demo", variant: activeVariant() } : {
    mode: "plan", target: { base_url: $("base-url").value.trim(), start_path: $("start-path").value.trim() || "/" },
    workflow: $("workflow").checked, requirements: requirements.value, explore: $("explore").checked,
  };
  submit("/api/runs", body);
});

$("cancel").addEventListener("click", async () => {
  $("cancel").disabled = true;
  try {
    if (running(current)) await api("/api/runs/" + current.id + "/cancel", {});
  } catch (error) {
    showError(error.message);
  } finally {
    $("cancel").disabled = false;
  }
});

window.addEventListener("hashchange", () => {
  const runId = location.hash.slice(1);
  if (RUN_ID.test(runId) && runId !== current?.id) selectRun(runId);
});

async function boot() {
  render(null);
  updateControls();
  config = await api("/api/config");
  $("version").textContent = "v" + config.version;
  $("workflow").disabled = !config.workflow_available;
  if (!config.workflow_available) $("flow-note").textContent = "运行 install-jiuwenswarm.cmd 后可用";
  renderModelState();
  const demoLines = config.demo_requirements.split(/\r?\n/).filter((line) => line.trim());
  $("demo-count").textContent = demoLines.length + " 条";
  $("demo-requirements").replaceChildren(...demoLines.map((text, index) =>
    h("li", {}, h("span", { class: "req-id", text: "R" + (index + 1) }), h("span", { text }))));
  setMode("demo");
  updateDemoLink();
  const records = await refreshHistory();
  // First visit: show what the demo checks. Afterwards keep the form short so history fits.
  if (records && !records.length) $("demo-requirements-box").open = true;
  const runId = location.hash.slice(1);
  if (RUN_ID.test(runId)) await selectRun(runId);
}

boot().catch((error) => showError("工作台初始化失败。" + error.message));
