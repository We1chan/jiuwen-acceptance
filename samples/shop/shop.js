"use strict";
const ui = id => document.getElementById(id);
let coupon = false;
let order = JSON.parse(localStorage.getItem("lastOrder") || "null");

function render() {
  const count = cartLS.list().reduce((sum, line) => sum + line.quantity, 0);
  const subtotal = cartLS.total();
  const eligible = coupon && subtotal >= 20;
  const amount = subtotal - (eligible ? 3 : 0);
  ui("count").textContent = count + " 件";
  ui("lines").textContent = cartLS.list().map(line => line.name + " × " + line.quantity).join("、") || "暂无商品";
  ui("amount").textContent = amount.toFixed(2) + " 元";
  ui("discount").textContent = eligible ? "已优惠" : coupon ? "未达门槛" : "未使用";
  ui("place").disabled = !count;
  ui("less").disabled = !cartLS.exists("book");
  ui("status").textContent = order ? order.status : "暂无订单";
  ui("cancel").disabled = !order || order.status !== "待发货";
  const visible = order && ["全部", order.status].includes(ui("filter").value);
  ui("order").textContent = visible ? order.description : "没有匹配订单";
  return amount;
}

function saveOrder() {
  localStorage.setItem("lastOrder", JSON.stringify(order));
}
const actions = {
  book: () => cartLS.add({id:"book", name:"方格笔记本", price:12.50}),
  pen: () => cartLS.add({id:"pen", name:"中性笔", price:5}),
  less: () => cartLS.quantity("book", -1),
  clear: () => { cartLS.destroy(); coupon = false; },
  coupon: () => { coupon = true; },
  place: () => {
    order = {status:"待发货", description:ui("lines").textContent + " · " + render().toFixed(2) + " 元"};
    saveOrder();
    cartLS.destroy();
    coupon = false;
  },
  cancel: () => { order.status = "已取消"; saveOrder(); }
};
for (const [id, action] of Object.entries(actions)) {
  ui(id).onclick = () => { action(); render(); };
}
ui("filter").onchange = render;
render();
