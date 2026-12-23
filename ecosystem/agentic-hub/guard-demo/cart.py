"""购物车页面。为了演示，用纯文本模拟页面。"""


class CartPage:
    def __init__(self) -> None:
        self._text = {"total": "27.00 元", "state": "未付款", "note": "满 20 元可用券"}

    def click(self, name: str) -> None:
        if name == "用券结算":
            self._text["total"] = "22.00 元"
        elif name == "付款":
            self._text["state"] = "已付款"

    def reload(self) -> None:
        pass

    def inner_text(self, field: str) -> str:
        return self._text[field]
