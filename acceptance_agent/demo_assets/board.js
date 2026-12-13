"use strict";

const fixed = location.pathname === "/fixed";
const key = "jiuwen-acceptance.demo.tasks";
const form = document.querySelector("#new-task");
const input = document.querySelector("#task");
const list = document.querySelector("#items");
const error = document.querySelector("#error");
const empty = document.querySelector("#empty");
const count = document.querySelector("#count");
const filters = [...document.querySelectorAll("[data-filter]")];
let tasks = fixed ? JSON.parse(localStorage.getItem(key) || "[]") : [];
let filter = "all";

function updateStorage() {
  if (fixed) localStorage.setItem(key, JSON.stringify(tasks));
}

function render() {
  const shown = tasks.filter((task) => filter === "all" || task.done === (filter === "done"));
  list.replaceChildren(...shown.map((task) => {
    const row = document.createElement("li");
    row.dataset.testid = "task-row";
    const label = document.createElement("label");
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = task.done;
    checkbox.dataset.testid = "task-done";
    checkbox.addEventListener("change", () => {
      task.done = checkbox.checked;
      updateStorage();
      render();
      const replacement = [...list.querySelectorAll("input")].find((item) => item.dataset.taskId === task.id);
      if (replacement) replacement.focus();
    });
    checkbox.dataset.taskId = task.id;
    const name = document.createElement("span");
    name.textContent = task.title;
    name.className = task.done ? "done" : "";
    label.append(checkbox, name);
    row.append(label);
    return row;
  }));
  empty.hidden = shown.length > 0;
  count.textContent = "共 " + tasks.length + " 项，已完成 " + tasks.filter((task) => task.done).length + " 项";
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const title = input.value.trim();
  error.hidden = Boolean(title);
  error.textContent = title ? "" : "请输入任务名称";
  input.setAttribute("aria-invalid", String(!title));
  if (!title) return;
  tasks.push({ id: crypto.randomUUID(), title, done: false });
  input.value = "";
  updateStorage();
  render();
});

for (const button of filters) {
  button.addEventListener("click", () => {
    filter = button.dataset.filter;
    for (const tab of filters) tab.setAttribute("aria-pressed", String(tab === button));
    render();
  });
}
render();
