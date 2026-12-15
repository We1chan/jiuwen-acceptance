"use strict";
const el = id => document.getElementById(id);
let seq = 0;
function render(files, state) {
  el("count").textContent = files.length + " 条";
  el("state").textContent = state;
  el("first").textContent = files[0] || "";
  el("results").replaceChildren(...files.map(name => {
    const row = document.createElement("li");
    row.textContent = name;
    return row;
  }));
}
el("reset").onclick = () => {
  ++seq;
  el("query").value = "";
  el("mode").value = "keyword";
  render([], "等待查询");
};
document.querySelector("form").onsubmit = async event => {
  event.preventDefault();
  const id = ++seq;
  const query = el("query").value.trim();
  if (!query) return render([], "请输入关键词");
  const params = new URLSearchParams({q:query, mode:el("mode").value});
  try {
    const result = await (await fetch("/search?" + params)).json();
    if (id !== seq) return;
    el("engine").textContent = result.engine + " · 临时库 · 合成文档";
    render(result.files, result.files.length ? "已找到" : "未找到");
  } catch {
    if (id === seq) render([], "查询异常");
  }
};
