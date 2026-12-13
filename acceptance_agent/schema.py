from __future__ import annotations

import re
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, model_validator

MAX_REQUIREMENTS = 12
MAX_STEPS_PER_CASE = 20
MAX_STEPS = 120
MAX_MODEL_CALLS = 8
FLOW_SECONDS = 420
EXECUTION_SECONDS = 180
ACTION_MS = 3500
ASSERT_MS = 1800
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
ROLES = {
    "button", "checkbox", "combobox", "heading", "link", "list", "listitem", "option",
    "radio", "searchbox", "spinbutton", "status", "switch", "tab", "textbox",
}
ATTRIBUTES = {
    "aria-checked", "aria-expanded", "aria-invalid", "aria-pressed", "aria-selected",
    "checked", "class", "disabled", "hidden", "title", "value",
}
KEYS = {"Enter", "Tab", "Escape", "Space"}

_UNSAFE_URL_CHARS = re.compile(r"[\x00-\x20\x7f\\]")
_REQUIREMENT_PREFIX = re.compile(r"^(?:R\d+\s*[:：、.)]\s*|[-*•]\s+|\d+[.、)]\s*)", re.I)
_CSS = re.compile(
    r'(?:[a-z][a-z0-9-]*)?(?:[.#][A-Za-z_][\w-]*|\[(?:type|name|role|data-testid|data-test|data-cy)'
    r'="[A-Za-z0-9_.: -]+"\])*', re.ASCII,
)


class WorkbenchError(Exception):
    """A configuration or execution error suitable for display in the workbench."""


_ERROR_TEXT = {
    "missing": "缺少必填字段",
    "extra_forbidden": "包含不支持的字段",
    "string_type": "需要文本",
    "int_type": "需要整数",
    "bool_type": "需要布尔值",
    "json_invalid": "不是有效的 JSON",
    "string_pattern_mismatch": "格式不符合要求",
    "literal_error": "取值不在允许范围内",
}


def error_text(error: dict, *, with_location: bool = True) -> str:
    """Turn one pydantic or FastAPI validation error into a Chinese message for users."""
    kind = error.get("type", "")
    message = str(error.get("msg", ""))
    if kind in {"value_error", "assertion_error"}:
        # The validators in this module already raise complete Chinese sentences.
        return message.removeprefix("Value error, ").removeprefix("Assertion failed, ")
    limits = error.get("ctx") or {}
    unit = "个字符" if kind.startswith("string") else "项"
    if kind in {"string_too_long", "too_long"}:
        text = f"不能超过 {limits.get('max_length')} {unit}"
    elif kind in {"string_too_short", "too_short"}:
        text = f"至少需要 {limits.get('min_length')} {unit}"
    else:
        text = _ERROR_TEXT.get(kind, message)
    location = ".".join(str(part) for part in error.get("loc", ()) if part != "body")
    return f"{location}：{text}" if with_location and location else text


def origin_of(value: str) -> str | None:
    try:
        parts = urlsplit(value)
        host = parts.hostname
        if (
            parts.scheme != "http" or host not in LOOPBACK_HOSTS
            or parts.username is not None or parts.password is not None or parts.port == 0
        ):
            return None
        address = f"[{host}]" if host == "::1" else host
        port = f":{parts.port}" if parts.port not in (None, 80) else ""
        return f"http://{address}{port}"
    except ValueError:
        return None


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Target(StrictModel):
    base_url: str = Field(max_length=250)
    start_path: str = Field(default="/", max_length=1800)

    @model_validator(mode="after")
    def validate_location(self) -> Target:
        base = self.base_url.strip()
        path = self.start_path.strip() or "/"
        if _UNSAFE_URL_CHARS.search(base) or _UNSAFE_URL_CHARS.search(path):
            raise ValueError("地址不能包含空格、反斜线或控制字符")
        origin = origin_of(base)
        if origin is None:
            raise ValueError("项目地址必须使用本机 HTTP，例如 http://127.0.0.1:3000")
        parts = urlsplit(base)
        if parts.path not in ("", "/") or parts.query or parts.fragment or "?" in base or "#" in base:
            raise ValueError("项目地址只填写协议、主机和端口，页面位置填写在页面路径")
        if (
            not path.startswith("/") or path.startswith("//") or urlsplit(path).netloc
            or re.search(r"%(?:0[0-9a-f]|1[0-9a-f]|7f|2f|5c)", path.split("?")[0], re.I)
        ):
            raise ValueError("页面路径必须从单个 / 开始")
        object.__setattr__(self, "base_url", origin)
        object.__setattr__(self, "start_path", path)
        return self

    @property
    def url(self) -> str:
        return self.base_url + self.start_path


class Requirement(StrictModel):
    id: str = Field(pattern=r"^R(?:[1-9]|1[0-2])$")
    text: str = Field(min_length=1, max_length=600)


def parse_requirements(raw: str) -> list[Requirement]:
    if len(raw) > 8000:
        raise WorkbenchError("需求文本总长度不能超过 8000 个字符")
    lines = [_REQUIREMENT_PREFIX.sub("", line.strip()).strip() for line in raw.splitlines() if line.strip()]
    if not 1 <= len(lines) <= MAX_REQUIREMENTS:
        raise WorkbenchError("每行一条需求，共需填写 1 至 12 条")
    if any(not line or len(line) > 600 for line in lines):
        raise WorkbenchError("每条需求需要包含 1 至 600 个字符")
    return [Requirement(id=f"R{i}", text=line) for i, line in enumerate(lines, 1)]


class Selector(StrictModel):
    by: Literal["role", "label", "placeholder", "text", "test_id", "css"]
    value: str = Field(min_length=1, max_length=180)
    name: str | None = Field(default=None, min_length=1, max_length=180)

    @model_validator(mode="after")
    def validate_selector(self) -> Selector:
        if not self.value.strip():
            raise ValueError("定位值不能为空")
        if self.by == "role":
            if self.value not in ROLES or not self.name or not self.name.strip():
                raise ValueError("role 定位需要受支持的角色和可访问名称")
            if self.name[0] in ".#[":  # A CSS candidate must be declared as CSS.
                raise ValueError("role 名称不能是 CSS 选择器")
        elif self.name is not None:
            raise ValueError("name 字段只适用于 role 定位")
        if self.by == "css" and not _CSS.fullmatch(self.value):
            raise ValueError("CSS 仅支持简单的标签、类、ID 和受支持的属性组合")
        if self.by == "label" and self.value[0] in ".#[":
            raise ValueError("label 必须是实际标签文本")
        return self


_LIST_CONTAINER = re.compile(r"(?:ul|ol|table)(?:[.#\[]|$)")


def _is_list_container(selector: Selector) -> bool:
    if selector.by == "role":
        return selector.value == "list"
    return selector.by == "css" and bool(_LIST_CONTAINER.match(selector.value))


class Locator(StrictModel):
    selector: Selector
    within: Selector | None = None
    within_text: str | None = Field(default=None, min_length=1, max_length=220)
    has_text: str | None = Field(default=None, min_length=1, max_length=220)

    @model_validator(mode="after")
    def validate_scope(self) -> Locator:
        if self.within_text is not None and self.within is None:
            raise ValueError("within_text 需要一个作用域选择器")
        return self


Operation = Literal[
    "fill", "click", "check", "uncheck", "select", "press", "reload",
    "assert_visible", "assert_count", "assert_text", "assert_contains", "assert_value",
    "assert_checked", "assert_enabled", "assert_attr",
]

STRING_OPS = {"fill", "select", "press", "assert_text", "assert_contains", "assert_value", "assert_attr"}
BOOLEAN_OPS = {"assert_visible", "assert_checked", "assert_enabled"}
NO_VALUE_OPS = {"click", "check", "uncheck", "reload"}
Value = StrictStr | StrictInt | StrictBool | None


class Step(StrictModel):
    op: Operation
    locator: Locator | None = None
    value: Value = None
    attribute: str | None = None

    @model_validator(mode="after")
    def validate_operation(self) -> Step:
        if (self.locator is None) != (self.op == "reload"):
            raise ValueError("只有 reload 不需要定位器")
        if self.op in STRING_OPS and (not isinstance(self.value, str) or len(self.value) > 600):
            raise ValueError(f"{self.op} 需要长度不超过 600 的文本值")
        if self.op in BOOLEAN_OPS and not isinstance(self.value, bool):
            raise ValueError(f"{self.op} 需要布尔值")
        if self.op == "assert_count" and (type(self.value) is not int or not 0 <= self.value <= 10000):
            raise ValueError("assert_count 需要非负整数")
        if self.op in NO_VALUE_OPS and self.value is not None:
            raise ValueError(f"{self.op} 不接收 value")
        if self.op == "press" and self.value not in KEYS:
            raise ValueError("只允许 Enter、Tab、Escape、Space")
        if self.op == "assert_attr" and self.attribute not in ATTRIBUTES:
            raise ValueError("该属性不在允许断言的列表中")
        if self.op != "assert_attr" and self.attribute is not None:
            raise ValueError("attribute 只适用于 assert_attr")
        if self.op == "assert_contains" and not self.value:
            raise ValueError("assert_contains 需要非空文本")
        return self

    @property
    def is_assertion(self) -> bool:
        return self.op.startswith("assert_")


class Case(StrictModel):
    requirement: Requirement
    steps: list[Step] = Field(min_length=1, max_length=MAX_STEPS_PER_CASE)

    @model_validator(mode="after")
    def validate_assertions(self) -> Case:
        if not any(step.is_assertion for step in self.steps):
            raise ValueError(f"{self.requirement.id} 缺少断言")
        collections = set()
        for step in self.steps:
            if not step.is_assertion:
                collections.clear()
                continue
            if step.op == "assert_count" and _is_list_container(step.locator.selector):
                # A list container exists even when empty, so counting it never measures the rows.
                raise ValueError(f"{self.requirement.id} 的 assert_count 统计的是列表容器本身，请把容器放在 within，target 选列表项")
            if step.op == "assert_count":
                if step.value > 1:
                    collections.add(step.locator)
                else:
                    collections.discard(step.locator)
            elif step.locator in collections:
                raise ValueError(f"{self.requirement.id} 的单元素断言使用了集合定位器")

        text = self.requirement.text
        if re.search(r"刷新|重新加载|\b(?:reload|refresh)\b", text, re.I):
            refreshes = [i for i, step in enumerate(self.steps) if step.op == "reload"]
            if not refreshes or not any(step.is_assertion for step in self.steps[refreshes[-1] + 1:]):
                raise ValueError(f"{self.requirement.id} 需要刷新操作和刷新后的断言")
        if re.search(r"筛选|过滤|仅显示|只显示|\bfilter\b", text, re.I):
            if not any(step.op in {"assert_visible", "assert_count"} for step in self.steps):
                raise ValueError(f"{self.requirement.id} 需要可见性或数量断言")
        return self


class Plan(StrictModel):
    schema_version: Literal[1] = 1
    cases: list[Case] = Field(min_length=1, max_length=MAX_REQUIREMENTS)

    @model_validator(mode="after")
    def validate_coverage(self) -> Plan:
        if [case.requirement.id for case in self.cases] != [f"R{i}" for i in range(1, len(self.cases) + 1)]:
            raise ValueError("计划必须按 R1 起始的顺序一条需求对应一个用例")
        if sum(len(case.steps) for case in self.cases) > MAX_STEPS:
            raise ValueError("计划总步骤超过 120 步")
        return self
