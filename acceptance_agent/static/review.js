"use strict";

function picture(record, path, caption) {
  return h("a", { href: artifact(record, path), target: "_blank", rel: "noopener" },
    h("span", { text: caption }), h("img", { loading: "lazy", src: artifact(record, path), alt: caption }));
}

function liveView(record) {
  const pair = record.cases.flatMap(c => c.steps.map((s, i) => [c.id, i + 1, s]))
    .filter(([, , s]) => s.screenshot).at(-1);
  if (!pair) return null;
  const [id, i, step] = pair;
  return h("section", { class: "live-view" },
    picture(record, step.screenshot, "浏览器实况 · " + id + " 第 " + i + " 步 · " + step.label + "　按步骤更新"));
}

function renderFlow(record) {
  const flow = record.workflow;
  if (!flow) return null;
  const flags = (flow.opinions || []).filter(f => f.risk || f.suggestion);
  return h("details", {class:"insight", open:true},
    h("summary", {}, "openJiuwen　" + flow.nodes.join(" → ")),
    flow.warning && h("p", {text: flow.warning}),
    (flow.objectives || []).map(row => h("p", {}, h("b", {text: row.id + "　"}), row.goal,
      h("span", {class:"negative", text:"反例　" + row.negative}))),
    flags.map(row => h("p", {class:"advice"}, h("b",{text: row.id + " 复核意见　"}), row.risk, " ", row.suggestion)),
    h("small", {text:"模型意见仅供审阅，执行以冻结计划为准。"}));
}

function reviewMatrix(record) {
  const review = record.review;
  if (!review) return null;
  const choices = [];
  const rows = review.matrix.map(row => {
    const risks = review.findings.filter(f => f.requirement === row.id);
    const checks = row.assertions.map(item => {
      const step = record.cases.find(c => c.id === row.id).steps[item.step - 1];
      return h("span", {class:"assertion tone-" + step.status,
        title: describeLocator(step.locator) + " · " + STATUS[step.status]},
        "#" + item.step + " " + step.label.replace("检查", "") + " " + describe(item.op,item.expected),
        step.actual !== null && " → " + describe(item.op, step.actual));
    });
    return h("div", {class:"matrix-row"}, h("b", {text:row.id}), h("div", {},
      h("div", {text: row.text}), h("div", {class:"assertions"}, checks),
      risks.map(f => {
        const step = row.assertions.find(a => a.step === f.step);
        const cb = f.replacement && h("input", {type:"checkbox", value:f.key});
        if (cb) choices.push(cb);
        return h("div", {class:"risk"},
          h("span", {}, "第 " + f.step + " 步　" + f.reason),
          review.recalled?.includes(f.key) && h("b", {text:"同一字段有已确认的历史漏检，请优先核对。"}),
          f.counterexample && h("span", {}, "「", h("b", {text: f.counterexample}), "」也包含「", step.expected, "」"),
          cb && h("label", {}, cb, " 将此步改为完整文本匹配"));
      })));
  });
  const action = actionButton("另存为待审计划", () => {
    const selected = choices.filter(c => c.checked).map(c => c.value);
    if (selected.length) submit("/api/runs/" + record.id + "/revise", {sha256:record.plan_sha256, selected});
  }, "file", "button primary");
  action.disabled = true;
  for (const cb of choices) cb.onchange = () => { action.disabled = !choices.some(c => c.checked); };
  const count = review.findings.length;
  return h("details", {class:"insight matrix",open: count > 0 || record.state === "planned"},
    h("summary", {}, "需求与断言　" + review.matrix.length + " 条需求",
      h("span", {class: count ? "risk-count" : "hint", text:count ? count + " 项待核对" : "规则未发现风险"})),
    rows, choices.length > 0 && h("div", {class:"decision"}, h("small", {text:"只修改勾选的断言，原记录保留。"}), action));
}

function doctorPanel(record) {
  const rows = record.diagnosis || [];
  const probes = Object.entries(record.review.probes || {});
  const recalled = new Set(record.review.recalled || []);
  const source = record.supplement;
  const flags = record.review.findings.filter(f => f.replacement && (recalled.has(f.key) ||
    rows.some(r => r.code === "weak" && r.requirement === f.requirement && r.step === f.step)));
  function memory(f) {
    const message = h("span", {role:"status"});
    const btn = h("button", {type:"button", class:"button", onclick: async () => {
      btn.disabled = true;
      try {
        const {remembered} = await api("/api/runs/" + record.id + "/remember",
          {sha256:record.plan_sha256, key:f.key, forget:recalled.has(f.key)});
        if (remembered) recalled.add(f.key); else recalled.delete(f.key);
        message.textContent = remembered ? "已记录字段指纹。相同项目再次验收时会提示。" : "已移除本地提醒。";
        render();
      } catch (err) { showError(err.message); }
      finally { btn.disabled = false; }
    }});
    function render() {
      btn.textContent = f.requirement + " 第 " + f.step + " 步 · " +
        (recalled.has(f.key) ? "已记住此项，取消提醒" : "确认是漏检并记住");
    }
    render();
    return h("div",{class:"decision"},btn,message);
  }
  return [
    source && h("div", {class:"insight"}, h("b", {text:"独立补测 · " + source.title}),
      h("p", {}, "已保留原计划，执行前请核实新的业务假设。", h("a",{href:"#"+record.source_id,text:"查看来源"}))),
    (rows.length || flags.length) ? h("section", {class:"insight"},
      h("strong",{text:"诊断线索 · 不改变验收结论"}),
      rows.map(r => h("p",{}, h("b",{text:r.requirement + (r.step ? " #" + r.step : "") + "　" + r.title}),
        "　" + r.evidence + " " + r.advice)),
      flags.map(memory)) : null,
    probes.length && !source ? h("details",{class:"insight"},
      h("summary",{}, "补充用例建议（" + probes.length + "）"),
      h("p",{text:"每次单独生成一条补测草案。保留原操作及断言，确认后再运行。"}),
      probes.map(([key,title]) => h("div",{class:"decision"}, h("span",{text:title}),
        actionButton("生成待审用例",()=>submit("/api/runs/"+record.id+"/supplement",
          {sha256:record.plan_sha256,key}),"file")))) : null
  ];
}

function reviewPanel(record) {
  if (!record.review) return [];
  const calls = record.model_calls;
  const tokens = calls.filter(c => Number.isInteger(c.tokens)).reduce((n,c) => n+c.tokens,0);
  const revision = record.revision;
  const note = h("div",{class:"run-metrics"},
    h("span",{text:record.elapsed_seconds + " 秒"}),
    h("span",{text:calls.length + " 次模型调用"}),
    tokens && h("span",{text:tokens.toLocaleString() + " Token"}) || null,
    h("code",{title:record.plan_sha256,text:"SHA-256  " + record.plan_sha256.slice(0,12)}));
  const change = revision && h("div", {class:"insight decision"},
    h("span", {}, "已调整 " + revision.accepted.length + " 处断言 · ",
    h("a", {href:"#"+record.source_id,text:"查看原计划 " + revision.from_sha256.slice(0,10)})),
    h("strong",{text:"确认后再执行"}));
  return [note, change, renderFlow(record), ...doctorPanel(record), reviewMatrix(record)];
}

function stepCompare(record, step) {
  return step.before && step.screenshot && h("details", {class:"step-compare"},
    h("summary", {}, "查看步骤前后截图"),
    h("div", {}, picture(record, step.before, "操作前"), picture(record, step.screenshot, "操作后")));
}
