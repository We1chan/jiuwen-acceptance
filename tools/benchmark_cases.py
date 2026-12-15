"""Frozen requirements and controlled single faults. No calls to a remote model."""
from acceptance_agent.demo import counter_plan, demo_plan
from acceptance_agent.schema import Case, Locator, Plan, Requirement, Selector, Step


def step(op, target=None, value=None):
    locator = Locator(selector=Selector(by="css", value=target)) if target else None
    return Step(op=op, locator=locator, value=value)


def extend(cases, rows):
    cases = list(cases)
    for text, steps in rows:
        requirement = Requirement(id=f"R{len(cases) + 1}", text=text)
        cases.append(Case(requirement=requirement, steps=steps))
    return Plan(cases=cases)


def board():
    def add(name):
        return [step("fill", "#task", name), step("press", "#task", "Enter")]

    return extend(demo_plan().cases, [
        ("初始页面显示空状态", [step("assert_visible", "#empty", True)]),
        ("按回车创建后输入框清空", [*add("日程"), step("assert_value", "#task", "")]),
        ("名称首尾空格自动去除", [*add("  报告  "), step("assert_text", "li", "报告")]),
        ("完成后取消勾选，计数显示“共 1 项，已完成 0 项”",
         [*add("文档"), step("check", 'input[type="checkbox"]'), step("uncheck", 'input[type="checkbox"]'),
          step("assert_contains", "#count", "共 1 项，已完成 0 项")]),
        ("空白提交应标记输入无效，再添加有效任务应清除错误",
         [*add(" "), Step(op="assert_attr", locator=step("click", "#task").locator,
                          attribute="aria-invalid", value="true"),
          *add("有效"), step("assert_visible", "#error", False)]),
    ])


def todo():
    def add(name):
        return [step("fill", ".new-todo", name), step("press", ".new-todo", "Enter")]

    return extend(counter_plan().cases, [
        ("新增任务后清空编辑框", [*add("二月"), step("assert_value", ".new-todo", "")]),
        ("添加两条后底部计数显示“2 items left”",
         [*add("蓝"), *add("绿"), step("assert_contains", ".todo-count", "2 items left")]),
        ("首次打开时列表底部隐藏", [step("assert_visible", ".footer", False)]),
        ("添加同名任务时保留两条", [*add("周报"), *add("周报"), Step(
            op="assert_count", value=2, locator=Locator(selector=Selector(by="css", value="li"),
                                                       within=Selector(by="css", value="ul.todo-list")))]),
        ("取消完成后清除按钮隐藏", [*add("测试"), step("check", ".toggle"),
                                      step("uncheck", ".toggle"), step("assert_visible", ".clear-completed", False)]),
    ])


def shop():
    def order(keys, field, value):
        actions = [step("reload") if x == "reload" else step("click", "#" + x) for x in keys.split()]
        return [*actions, step("assert_contains", "#" + field, value)]

    return extend([], [
        ("空购物车不可下单", [step("assert_enabled", "#place", False)]),
        ("加一本笔记本后商品数量显示“1 件”", order("book", "count", "1 件")),
        ("购买笔记本和笔时合计显示“17.50 元”", order("book pen", "amount", "17.50 元")),
        ("买两本用券后应付显示“22.00 元”", order("book book coupon", "amount", "22.00 元")),
        ("只买笔用券提示“未达门槛”", order("pen coupon", "discount", "未达门槛")),
        ("减少唯一一本后购物车数量为“0 件”", order("book less", "count", "0 件")),
        ("混合购买后清空应付金额为“0.00 元”", order("book pen clear", "amount", "0.00 元")),
        ("刷新后保留购物车，数量为“2 件”", order("pen pen reload", "count", "2 件")),
        ("模拟下单后状态为“待发货”", order("book place", "status", "待发货")),
        ("取消后刷新订单状态为“已取消”", order("pen place cancel reload", "status", "已取消")),
        ("已取消订单在待发货筛选中不可见", [step("click", "#pen"), step("click", "#place"),
         step("click", "#cancel"), step("select", "#filter", "待发货"), step("assert_visible", "#order", True),
         step("assert_text", "#order", "没有匹配订单")]),
        ("恰好达到 20 元门槛时用券显示“已优惠”", order("pen pen pen pen coupon", "discount", "已优惠")),
    ])


def search():
    def query(text, filename=False):
        mode = [step("select", "#mode", "文件名")] if filename else []
        return [*mode, step("fill", "#query", text), step("click", "#search")]

    return extend([], [
        ("正文查 budget 计数为“2 条”", [*query("budget"), step("assert_contains", "#count", "2 条")]),
        ("正文查 orchid 命中 alpha.txt", [*query("orchid"), step("assert_text", "#first", "alpha.txt")]),
        ("文件名查 beta 匹配两个文件", [*query("beta", True), step("assert_count", "li", 2)]),
        ("大写 ALPHA 也能命中文件名，状态显示“已找到”",
         [*query("ALPHA", True), step("assert_contains", "#state", "已找到")]),
        ("无结果时提示“未找到”", [*query("unknown"), step("assert_contains", "#state", "未找到")]),
        ("空白输入提示输入关键词", [*query("  "), step("assert_text", "#state", "请输入关键词")]),
        ("查询后重置应清空关键词和结果", [*query("budget"), step("assert_count", "li", 2),
         step("click", "#reset"), step("assert_value", "#query", ""), step("assert_count", "li", 0)]),
        ("去除查询两端空格，正文查 river 时计数为“1 条”",
         [*query("  river  "), step("assert_contains", "#count", "1 条")]),
        ("文件名搜索不能命中只在正文出现的 orchid",
         [*query("orchid", True), step("assert_text", "#state", "未找到"), step("assert_count", "li", 0)]),
        ("查询结果应替换上一轮内容", [*query("orchid"), step("assert_text", "#first", "alpha.txt"),
         *query("azure"), step("assert_text", "#first", "beta.txt"), step("assert_count", "li", 1)]),
    ])


SUITES = {"board": board, "todo": todo, "shop": shop, "search": search}
# (fault name, asset, exact source fragment, replacement)
FAULTS = {
    "board": [
        ("不保存任务", "board.js", "if (fixed) localStorage", "if (false) localStorage"),
        ("丢失空白校验", "board.js", "String(!title)", "String(false)"),
        ("提交后未清空", "board.js", 'input.value = "";', 'input.value = title;'),
        ("添加时跳过去空格", "board.js", "input.value.trim()", "input.value"),
        ("完成数多出一位", "board.js", "项，已完成 ", "项，已完成 1"),
        ("筛选失效", "board.js", 'filter = button.dataset.filter;', 'filter = "all";'),
    ],
    "todo": [
        ("零项错报十项", "template.js", "{activeTodos}", "{activeTodos === 0 ? 10 : activeTodos}"),
        ("两项错报十二项", "template.js", "{activeTodos}", "{activeTodos === 2 ? 12 : activeTodos}"),
        ("单数误用复数", "template.js", '1 ? "" : "s"', '1 ? "s" : "s"'),
        ("新增后残留内容", "view.js", 'self.$newTodo.value = "";', "void 0;"),
        ("清除已完成失效", "controller.js", "self.removeCompletedItems();", "void 0;"),
        ("Active 取错分组", "controller.js", "self.model.read({ completed: false }",
         "self.model.read({ completed: true }"),
    ],
    "shop": [
        ("数量十位错误", "shop.js", '= count + " 件"', '= (count + 10) + " 件"'),
        ("多收一百元", "shop.js", "= amount.toFixed(2)", "= (100 + amount).toFixed(2)"),
        ("优惠不扣款", "shop.js", "eligible ? 3 : 0", "eligible ? 0 : 0"),
        ("门槛不含等号", "shop.js", "subtotal >= 20", "subtotal > 20"),
        ("取消状态反转", "shop.js", 'status = "已取消"', 'status = "并非已取消"'),
        ("忽略订单筛选", "shop.js", 'includes(ui("filter").value)', 'includes("全部")'),
    ],
    "search": [
        ("计数多十条", "search.js", 'files.length + " 条"', '(files.length + 10) + " 条"'),
        ("命中提示反转", "search.js", '? "已找到"', '? "并非已找到"'),
        ("空结果状态混淆", "search.js", ': "未找到"', ': "已找到"'),
        ("不切换文件名模式", "search.js", 'mode:el("mode").value', 'mode:"keyword"'),
        ("重置后保留查询", "search.js", 'el("query").value = "";', "void 0;"),
        ("结果追加未替换", "search.js", ".replaceChildren(", ".append("),
    ],
}
