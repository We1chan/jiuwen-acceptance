"use strict";
const el = id => document.getElementById(id);
const put = (id, text) => { el(id).textContent = text; };
const create = (tag, text) => {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
};
const wait = () => new Promise(resolve => setTimeout(resolve,
  matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 330));
const library = {
  count: {
    name:"交付清单", field:"剩余任务", expected:"0 items left",
    goal:"完成全部两项任务后，剩余计数应显示 0 items left。",
    lead:"勾完两项任务，页面仍显示剩余十项。一次通过的测试，能证明计数正确吗？",
    steps:["勾选「整理验收材料」","勾选「核对版本号」"],
    mount(broken) {
      const boxes = ["整理验收材料","核对版本号"].map(name => {
        const box = document.createElement("input");
        box.type="checkbox";
        const label=create("label","");
        label.append(box,name);
        el("fields").append(label);
        return box;
      });
      function render() {
        const n=boxes.filter(b=>!b.checked).length;
        const count=broken && !n ? 10 : n;
        put("actual", count + (count===1?" item left":" items left"));
      }
      boxes.forEach(b=>b.onchange=render);
      render();
      return boxes;
    }
  },
  money: {
    name:"文具清单", field:"应付金额", expected:"22.00 元",
    goal:"购买两本单价 12.50 元的笔记本，使用 3 元优惠后应付 22.00 元。",
    lead:"优惠后金额多了一百元。试试看，仅检查页面包含正确金额会漏掉什么。",
    steps:["添加第二本笔记本","应用满 20 减 3 优惠"],
    mount(broken) {
      const qty=create("p",""), add=create("button","增加一本"), coupon=create("button","使用优惠");
      el("fields").append(qty,add," ",coupon);
      let n=1, used=false;
      function render() {
        qty.textContent="笔记本 × "+n+"　单价 12.50 元";
        add.disabled=n===2; coupon.disabled=n<2||used;
        coupon.textContent=used?"已优惠 3 元":"使用优惠";
        const total=n*1250-(used?300:0)+(used&&broken?10000:0);
        put("actual",(total/100).toFixed(2)+" 元");
      }
      add.onclick=()=>{n++;render();};coupon.onclick=()=>{used=true;render();};
      render();return [add,coupon];
    }
  },
  state: {
    name:"模拟订单", field:"订单状态", expected:"paid",
    goal:"在模拟订单确认收款后，订单状态应变为 paid。",
    lead:"付款状态仍是 unpaid，检查 paid 却能通过。试着让测试排除相反的状态。",
    steps:["模拟收款","确认到账"],
    mount(broken) {
      const start=create("button","模拟收款"), done=create("button","确认到账");
      el("fields").append(create("p","模拟订单 #417 · 无真实资金往来"), start," ",done);
      put("actual","unpaid"); done.disabled=true;
      start.onclick=()=>{start.disabled=true;done.disabled=false;put("actual","pending");};
      done.onclick=()=>{done.disabled=true;put("actual",broken?"unpaid":"paid");};
      return [start,done];
    }
  }
};
let scene, running=false, historyRows=[];
function reset(id) {
  if(running) return;
  scene=id;
  const s=library[id];
  document.querySelectorAll("nav button").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.id===id)));
  put("lead",s.lead);put("appName",s.name);put("label",s.field);put("goal",s.goal);
  put("variant","注错版");put("stepNo","第 1 轮 / 3");
  put("go","执行原计划");put("note","当前采用包含匹配。运行后可以核对完整结果，再决定是否收紧断言。");
  el("fields").replaceChildren();s.mount(true);renderPlan(false);
  el("rows").replaceChildren();historyRows=[];el("save").disabled=true;el("empty").hidden=false;
}
function renderPlan(exact) {
  const s=library[scene];
  const steps=[...s.steps, "检查"+s.field+(exact?"等于":"包含")+"「"+s.expected+"」"];
  el("steps").replaceChildren(...steps.map(x=>create("li",x)));
  return {scenario:scene,actions:s.steps,field:s.field,op:exact?"assert_text":"assert_contains",expected:s.expected};
}
async function run() {
  if(running) return;
  if(historyRows.length===3) return reset(scene);
  const s=library[scene], round=historyRows.length, exact=round>0, broken=round!==2;
  running=true;
  const controls=[...document.querySelectorAll("nav button,#go,#reset,#save")];
  controls.forEach(x=>x.disabled=true);
  el("fields").inert=true;
  try {
    const version=broken?"注错版":"修复版";
    put("variant",version);put("stepNo","第 "+(round+1)+" 轮 / 3");put("go","正在运行…");
    put("note","从初始状态执行，逐步核对页面字段。");
    const plan=renderPlan(exact);
    const bytes=new TextEncoder().encode(JSON.stringify(plan));
    const hash=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),
      n=>n.toString(16).padStart(2,"0")).join("");
    el("fields").replaceChildren();
    const buttons=s.mount(broken), trace=[];
    for(const [i,button] of buttons.entries()){
      const item=el("steps").children[i];
      item.classList.add("active"); await wait(); button.click();
      trace.push({action:s.steps[i],observed:el("actual").textContent});
      item.classList.remove("active");
    }
    const last=el("steps").lastElementChild;
    last.classList.add("active");await wait();last.classList.remove("active");
    const actual=el("actual").textContent;
    const pass=exact ? actual===plan.expected : actual.includes(plan.expected);
    const missed=pass && actual!==plan.expected;
    const row={round:round+1,version,plan,sha256:hash,trace,actual,pass,missed};
    const tr=document.createElement("tr");
    for(const value of [row.round,version,exact?"完整匹配":"包含匹配",plan.expected,actual,
                        missed?"通过 · 漏检":pass?"通过":"不通过",hash.slice(0,12)]) tr.append(create("td",value));
    tr.cells[5].className=missed?"miss":pass?"pass":"fail";tr.cells[6].title=hash;
    el("rows").append(tr);historyRows.push(row);el("empty").hidden=true;
    put("note",missed?"漏检了！「"+actual+"」也包含「"+plan.expected+"」。这是独立字段，建议改为完整匹配。":
      !pass?"检查失败。期望「"+plan.expected+"」，读到「"+actual+"」。保持这份计划不变，换到修复版复验。":
      round===2&&historyRows[1].sha256===hash?"修复版通过。第二、三轮的计划摘要一致，变化来自示例应用。":"本轮检查通过。");
    put("go",["确认完整匹配并重测","用同一计划复验修复版","再试一次"][round]);
  } catch(e) {
    put("note","运行未完成。请使用支持 Web Crypto 的浏览器，通过 HTTPS 打开此页。");
    put("go","重新执行");
  } finally {
    running=false;el("fields").inert=false;controls.forEach(x=>x.disabled=false);
    el("save").disabled=!historyRows.length;
  }
}
el("save").onclick=()=>{
  const data=JSON.stringify({type:"browser-lab",scenario:scene,rounds:historyRows},null,2);
  const a=document.createElement("a");
  a.href=URL.createObjectURL(new Blob([data],{type:"application/json"}));
  a.download="jiuwen-"+scene+".json";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
};
el("go").onclick=run;el("reset").onclick=()=>reset(scene);
el("help").onclick=()=>el("guide").showModal();el("close").onclick=()=>el("guide").close();
document.querySelectorAll("nav button").forEach(b=>b.onclick=()=>reset(b.dataset.id));
reset("count");
