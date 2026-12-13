() => {
  const clean = (value) => (value || "").replace(/\s+/g, " ").trim().slice(0, 150);
  const visible = (el) => el.getClientRects().length && getComputedStyle(el).visibility === "visible";
  const excluded = 'input[type="password"],input[type="hidden"],input[type="file"],input[autocomplete="one-time-code"]';
  const nameOf = (el) => clean(
    el.getAttribute("aria-label") ||
    el.getAttribute("aria-labelledby")?.split(/\s+/).map((id) => document.getElementById(id)?.textContent).join(" ") ||
    Array.from(el.labels || []).map((label) => label.textContent).join(" ") ||
    el.getAttribute("placeholder") ||
    (el.matches("button,a,[role],label,summary") ? el.innerText : "") ||
    el.getAttribute("title")
  );
  const roleOf = (el) => {
    const explicit = el.getAttribute("role");
    if (explicit) return explicit.split(/\s/)[0];
    if (el.matches("button,input[type=submit],input[type=button]")) return "button";
    if (el.matches("a[href]")) return "link";
    if (el.matches("select")) return "combobox";
    if (el.matches("input[type=checkbox]")) return "checkbox";
    if (el.matches("input[type=radio]")) return "radio";
    if (el.matches("input[type=number]")) return "spinbutton";
    if (el.matches("input[type=search]")) return "searchbox";
    if (el.matches("input,textarea,[contenteditable=true]")) return "textbox";
    return "";
  };
  const candidates = [];
  const controls = "input,textarea,button,select,[role],[contenteditable=true],a[href],summary";
  const markers = "[data-testid],[data-test],[data-cy],[id],li,tr,output";
  // Lists, live regions and short labelled text (counters, hints) so plans can scope rows and assert on them.
  const regions = "ul[class],ol[class],table[class],[role=list],[role=status],[role=alert],[aria-live]";
  const labels = ":is(span,p,small,strong,label)[class]";
  const shortText = (el) => {
    const length = (el.innerText || "").trim().length;
    return length > 0 && length <= 80 && el.children.length <= 2;
  };
  const elements = [...new Set([
    ...document.querySelectorAll("main :is(" + controls + ")"),
    ...document.querySelectorAll(controls),
    ...document.querySelectorAll(markers),
    ...document.querySelectorAll(regions),
    ...[...document.querySelectorAll(labels)].filter(shortText)
  ])].filter((el) => visible(el) && !el.matches(excluded)).slice(0, 130);

  for (const el of elements) {
    const name = nameOf(el);
    const role = roleOf(el);
    const tag = el.tagName.toLowerCase();
    const text = clean(el.matches(controls) ? (name || el.innerText) : el.innerText);
    const add = (by, value, extra = {}) => {
      if (value) candidates.push({ by, value, ...extra, context: text || name || tag });
    };
    if (el.getAttribute("data-testid")) add("test_id", el.getAttribute("data-testid"));
    if (role && name) add("role", role, { name });
    if (name && (el.labels?.length || el.hasAttribute("aria-label"))) add("label", name);
    if (el.getAttribute("placeholder")) add("placeholder", clean(el.getAttribute("placeholder")));
    if (el.id && /^[A-Za-z_][\w-]*$/.test(el.id)) add("css", "#" + el.id);
    for (const attr of ["data-test", "data-cy", "name", "type"]) {
      const value = el.getAttribute(attr);
      if (value && /^[A-Za-z0-9_.: -]+$/.test(value)) add("css", tag + "[" + attr + '="' + value + '"]');
    }
    const collection = ["li", "tr", "output"].includes(tag) || el.matches("input,textarea,select");
    if (collection || el.matches(regions) || el.matches(labels)) {
      if (collection) add("css", tag);
      for (const className of Array.from(el.classList).slice(0, 2)) {
        if (/^[A-Za-z_][\w-]*$/.test(className)) add("css", tag + "." + className);
      }
    }
    if (text && !name && !el.matches("input,textarea,select")) add("text", text);
  }
  const privateValues = Array.from(document.querySelectorAll(excluded))
    .filter((el) => !el.matches('input[type="hidden"]'))
    .map((el) => el.value).filter(Boolean);
  return { candidates, privateValues, title: clean(document.title) };
}
