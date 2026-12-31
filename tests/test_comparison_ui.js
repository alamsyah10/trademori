"use strict";
// Small offline DOM stub: verify render/export logic without a browser dependency.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");

class Element {
  constructor(){this.children=[];this.hidden=false;this.value="";this.textContent="";}
  append(...items){this.children.push(...items);}
  replaceChildren(...items){this.children=[...items];}
  insertRow(){const row=new Element();this.append(row);return row;}
  insertCell(){const cell=new Element();this.append(cell);return cell;}
  add(option){this.append(option);}
  click(){this.clicked=true;}
  setAttribute(){}
}
const dom=new Map();
let blob;
const context=vm.createContext({
  document:{
    getElementById(id){if(!dom.has(id))dom.set(id,new Element());return dom.get(id);},
    createElement(){return new Element();}
  },
  window:{addEventListener(){}},
  Option:class {},
  Blob,
  URL:{createObjectURL(value){blob=value;return "blob:fake";},revokeObjectURL(){}},
  setTimeout(){},
  clearTimeout(){},
});
// Skip the startup network request; exercise the real functions below.
const source=fs.readFileSync(path.join(__dirname,"../web/app.js"),"utf8").replace(/\r\n/g,"\n");
const boot=source.lastIndexOf("\nbusy=true;\nupdate();");
assert.ok(boot>0);
vm.runInContext(source.slice(0,boot),context);
const row=(strategy,params)=>({strategy,params, warmup:60,trades:1,wins:1,losses:0,flat:0,
  net_pnl:1,return_pct:.02,drawdown:0,fees:2,win_rate:100,profit_factor:null,expectancy:1,
  no_signal:0,rejected:0,stress_net:-1,early:null,late:{net_pnl:1,trades:1}});
context.report={source:"demo",start:"2025-01-01",end:"2025-01-02",hour:20,capital:5000,
  fee_pct:.05,slip_pct:.05,candidates:2,eligible:1,early_days:0,late_days:1,
  early_end:"2025-01-01",eligible_dates:["2025-01-02"],excluded:[{day:"2025-01-01",reason:"warmup"}],
  rows:[row("ema_crossover",{fast:5,slow:10}),row("bollinger_bands",{period:20,deviation:2})]};
vm.runInContext('renderComparison(report)',context);
assert.equal(dom.get("compareCoverage").textContent,"1 / 2");
assert.equal(dom.get("compareHead").children[0].children.length,3);
const metrics=dom.get("compareBody").children;
assert.equal(metrics.length,16);
assert.equal(metrics[0].children[1].className,"plus");
assert.equal(metrics[5].children[1].textContent,"—");
assert.equal(metrics[11].children[1].className,"minus");
assert.equal(metrics[12].children[1].textContent,"—");
assert.match(dom.get("compareGaps").textContent,/1 pemanasan tidak lengkap/);
assert.match(dom.get("compareSplit").textContent,/0 sesi valid/);
vm.runInContext('$("exportComparison").onclick()',context);
assert.ok(blob instanceof Blob);
blob.text().then(csv=>{
  assert.match(csv,/"\{""fast"":5,""slow"":10\}"/);
  assert.match(csv,/2025-01-01:warmup/);
  assert.equal(csv.split("\r\n").length,3);
  vm.runInContext('historicalView="compare";tab(true);',context);
  assert.equal(dom.get("compareResults").hidden,true);
  assert.equal(dom.get("compareButton").hidden,true);
  vm.runInContext('tab(false);',context);
  assert.equal(dom.get("compareResults").hidden,false);
  assert.equal(dom.get("history").hidden,true);
  console.log("Comparison UI render, CSV and tab state OK");
}).catch(error=>{console.error(error);process.exitCode=1;});
