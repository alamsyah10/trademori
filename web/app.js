"use strict";
const $ = id => document.getElementById(id);
const show = (id, ok) => { $(id).hidden = !ok; };
const put = (id, value) => { $(id).textContent = value; };
const fmt = (n, digits=2) => n.toLocaleString("id-ID", {maximumFractionDigits:digits});
const yen = (n, signed=false) => (n<0 ? "−" : signed && n>0 ? "+" : "")+"¥"+fmt(Math.abs(n));
const pad = n => String(n).padStart(2,"0");
let paper = false, running = false, busy = false, session = null, timer, journal = [];
const strategies = new Map();
let historicalView = null, comparisonRows = [];
const strategyLabel = name => strategies.get(name)?.label ?? name;
const strategyFields = (name, params) => (strategies.get(name)?.fields ?? [])
  .map(field => [field.label,params?.[field.key] ?? field.default]);
const summaryLabel = r => [strategyLabel(r.strategy),
  ...strategyFields(r.strategy,r.params).map(([key,value])=>key+" "+fmt(Number(value)))].join(" · ");

function settings(){
  const values = Object.fromEntries(["capital","fee","slip","hour","source","days","end","strategy"]
    .map(key=>[key,$(key).value]));
  values.params = Object.fromEntries([...$("strategyFields").querySelectorAll("input")]
    .map(input=>[input.name,input.value]));
  return values;
}

function configureStrategy(values={}){
  const spec = strategies.get($("strategy").value);
  $("strategyFields").replaceChildren();
  for(const field of spec.fields){
    const label = document.createElement("label");
    label.textContent = field.label;
    const input = document.createElement("input");
    Object.assign(input,{type:"number",name:field.key,min:field.minimum,max:field.maximum,
      step:field.step,value:values[field.key] ?? field.default,required:true});
    label.append(input);
    $("strategyFields").append(label);
  }
  put("rule",spec.description);
  put("warmup",spec.warmup ? spec.warmup+" candle sebelum sesi · "+spec.warmup*5/60+" jam" :
      "Rentang awal · 3 candle dalam sesi");
  put("warmupHelp",spec.warmup ?
    "Indikator memakai "+spec.warmup+" candle sebelumnya. Untuk CSV, sertakan data pemanasan tanpa jeda." :
    "Sinyal pertama dapat muncul saat candle keempat ditutup.");
}

async function initStrategies(){
  const response = await fetch("/api/strategies",{
    headers:{"X-Session":document.querySelector('meta[name="token"]').content},
    signal:AbortSignal.timeout(15000)
  });
  if(!response.ok) throw Error("Strategi tidak dapat dimuat. Muat ulang halaman.");
  for(const spec of await response.json()){
    strategies.set(spec.name,spec);
    $("strategy").add(new Option(spec.label,spec.name));
    $("strategyFilter").add(new Option(spec.label,spec.name));
  }
  $("strategyFilter").add(new Option("Adaptif","adaptive"));
  configureStrategy();
}

$("strategy").onchange = ()=>configureStrategy();
function exportTrade(trade, result){
  return {...trade,strategy:result.strategy,...result.params};
}

for (let i=6; i<=22; i++) {
  $("hour").add(new Option(pad(i)+":00 – "+pad(i+2)+":00", i, false, i===20));
}
function update(){
  const source = $("source").value;
  show("csvsettings",source==="csv");
  show("gmosettings",source==="gmo");
  $("parameters").disabled = busy || running;
  $("submit").disabled = busy;
  show("compareButton",!paper && !running); $("compareButton").disabled=busy;
  show("check",!running); $("check").disabled=busy;
  show("checkws",paper && !running); $("checkws").disabled=busy;
  $("backtab").disabled = busy || running;
  $("papertab").disabled = busy && !running;
  $("labtab").disabled = busy && !running;
  $("archivetab").disabled = busy && !running;
  put("papertab",running ? "● Simulasi langsung" : "Simulasi langsung");
  show("submit",!running);
  show("seriesPanel",paper);
  $("cycles").disabled=!paper||running||busy;
  put("stopPlan",paper && $("useAdaptive").checked?"ATR · trailing":"−0,8% / +1,6%");
  show("paperLimits",paper);
  show("stop",running);
  $("stop").disabled = busy;
  put("risk",yen(Number($("capital").value)*.005));
  put("submit",busy?"Memproses…":paper?"Mulai simulasi →":"Jalankan uji →");
  put("caption",paper?"Order book WebSocket · worker 1 detik. Sesi dimulai pada batas 5 menit berikutnya.":
    source==="gmo"?"Unduh data publik. Pengujian 90 hari bisa memakan waktu beberapa menit.":
    source==="demo"?"Data buatan, tanpa koneksi internet.":"CSV lokal · 5 menit · waktu JST. Format ada di README.");
}
function tab(isPaper){
  show("lab",false); $("labtab").setAttribute("aria-pressed",false);
  show("workspace",true);
  show("archive",false);
  $("archivetab").setAttribute("aria-pressed",false);
  paper = isPaper;
  show("history",!paper && historicalView==="single");
  show("compareResults",!paper && historicalView==="compare"); show("paper",paper); show("backsettings",!paper); if(!running)show("error",false);
  $("backtab").setAttribute("aria-pressed",!paper);
  $("papertab").setAttribute("aria-pressed",paper);
  put("title",paper?"Simulasi langsung":"Uji strategi");
  update();
}
$("backtab").onclick = ()=>tab(false);
$("papertab").onclick = ()=>tab(true);
$("setup").oninput = update;

async function api(path,payload) {
  const response = await fetch("/"+path,{method:"POST",headers:{
    "Content-Type":"application/json","X-Session":document.querySelector('meta[name="token"]').content
  }, body:JSON.stringify(payload),signal:AbortSignal.timeout(["test","compare"].includes(path)?300000:35000)});
  const result = await response.json();
  if(!response.ok) throw Error(result.error || "Data tidak tersedia.");
  return result;
}
function chart(values, id="chart"){
  const lo = values.reduce((a,b)=>Math.min(a,b)), hi = values.reduce((a,b)=>Math.max(a,b));
  const y = v => hi===lo ? 100 : 174-(v-lo)/(hi-lo)*148;
  const width = id==="pnlChart" ? 535 : 591;
  const points = values.map((v,i)=>[i*width/(values.length-1), y(v)]);
  const path = "M"+points.map(p=>p.join(",")).join(" L");
  const ticks = lo===hi ? [lo] : [hi,(hi+lo)/2,lo];
  $(id).innerHTML = `<defs><linearGradient id="shade-${id}" x2="0" y2="1"><stop stop-color="#bef288" stop-opacity=".28"/><stop offset="1" stop-color="#bef288" stop-opacity="0"/></linearGradient></defs>
    ${ticks.map(v=>`<path d="M0 ${y(v)}h${width+4}" stroke="#466455"/><text x="687" y="${y(v)+5}" text-anchor="end" font-size="14" fill="#d1e5d6">${yen(v)}</text>`).join("")}
    <path d="${path} L${width} 196 L0 196 Z" fill="url(#shade-${id})"/>
    <path d="M0 ${y(values[0])}h${width+4}" stroke="#d9e5db" stroke-dasharray="5 5"/>
    <path d="${path}" stroke="#c7f38b" stroke-width="3" stroke-linejoin="round" fill="none"/>
    <circle cx="${width}" cy="${points.at(-1)[1]}" r="5" fill="#c7f38b"/>`;
}
function render(r, params){
  const {trades,curve,balance,start}=r;
  journal=trades.map(t=>exportTrade(t,r));
  put("testStrategy",summaryLabel(r));
  put("dataset", {gmo:"GMO COIN · HISTORIS",csv:"CSV LOKAL",demo:"DEMO · DATA SINTETIS"}[params.source]);
  put("dates",curve[0].day+" — "+curve.at(-1).day+" · "+pad(params.hour)+":00 JST");
  put("balance",yen(balance));
  put("gain",yen(balance-start,true)+"  ("+fmt((balance/start-1)*100)+"%)");
  $("gain").className=balance<start?"loss":"profit";
  chart([start,...curve.map(p=>p.balance)]);
  put("count",trades.length);put("win",trades.length?fmt(r.wins/trades.length*100)+"%":"—");
  put("dd",fmt(r.drawdown)+"%");put("fees",yen(r.fees));
  put("stress","Jika slippage naik dari "+fmt(+params.slip,3)+"% ke "+fmt(+params.slip*2,3)+"% per sisi, hasil bersihnya "+yen(r.stress,true)+".");
  $("entries").replaceChildren();
  for(const t of [...trades].reverse()){
    const row=$("entries").insertRow();
    for(const v of [t.day,t.entered+"–"+t.exited,fmt(t.qty,5),t.reason,yen(t.net,true)]){
      row.insertCell().textContent=v;
    }
    row.lastChild.className=t.net<0?"minus":"plus";
  }
  $("export").disabled=!journal.length;
  const rejected=curve.filter(p=>p.reason.includes("biaya")||p.reason.includes("Lot")).length;
  const gaps = r.missing_warmup ? " ("+r.missing_warmup+" karena pemanasan)" : "";
  put("skips",curve.length+" sesi · "+r.skipped+" data tidak lengkap"+gaps+" · "+rejected+" ditolak oleh batas biaya/risiko · "+
    (curve.length-r.skipped-rejected-trades.length)+" tanpa sinyal. Jam keluar menunjukkan awal candle 5 menit.");
}
$("export").onclick = ()=>save(journal,"trademori-historis.csv");
function renderComparison(r){
  const labels={gmo:"GMO COIN · HISTORIS",csv:"CSV LOKAL",demo:"DEMO · DATA SINTETIS"};
  put("compareSource",labels[r.source]);
  put("compareRange",r.start+" — "+r.end+" · "+pad(r.hour)+":00 JST");
  put("compareCoverage",r.eligible+" / "+r.candidates);
  const missing=r.excluded.filter(item=>item.reason==="session").length;
  put("compareGaps",missing+" sesi tidak lengkap · "+(r.excluded.length-missing)+" pemanasan tidak lengkap · dikeluarkan dari semua strategi.");
  put("compareCosts","Modal: "+yen(r.capital)+" · Fee "+fmt(r.fee_pct,3)+"% · Slippage "+fmt(r.slip_pct,3)+"% per sisi");
  put("compareSplit",r.early_end
    ? "Paruh awal hingga "+r.early_end+": "+r.early_days+" sesi valid. Paruh akhir: "+r.late_days+" sesi valid. Bukan uji out-of-sample."
    : "Hanya satu tanggal; paruh awal tidak tersedia.");
  const head=$("compareHead");
  head.replaceChildren();
  const header=head.insertRow();
  function heading(label){
    const el=document.createElement("th");
    el.scope="col";el.textContent=label;header.append(el);return el;
  }
  heading("Metrik");
  for(const row of r.rows){
    const el=heading(strategyLabel(row.strategy));
    const detail=document.createElement("small");
    detail.textContent=strategyFields(row.strategy,row.params)
      .map(([key,value])=>key+" "+fmt(Number(value))).join(" · ") || "Rentang 3 candle";
    el.append(detail);
  }
  const numeric=n=>n==null?"—":fmt(n);
  const pct=n=>n==null?"—":fmt(n)+"%";
  const money=n=>n==null?"—":yen(n,true);
  const metrics=[
    ["P&L bersih",row=>row.net_pnl,money,true],
    ["Return",row=>row.return_pct,pct,true],
    ["Transaksi",row=>row.trades,numeric],
    ["Menang / kalah / impas",row=>[row.wins,row.losses,row.flat].join(" / "),String],
    ["Win rate",row=>row.win_rate,pct],
    ["Profit factor",row=>row.profit_factor,numeric],
    ["Rata-rata P&L / transaksi",row=>row.expectancy,money,true],
    ["Drawdown",row=>row.drawdown,pct],
    ["Total fee",row=>row.fees,n=>yen(n)],
    ["Tanpa sinyal",row=>row.no_signal,numeric],
    ["Ditolak biaya / risiko",row=>row.rejected,numeric],
    ["P&L slippage 2×",row=>row.stress_net,money,true],
    ["P&L paruh awal",row=>row.early?.net_pnl,money,true],
    ["Transaksi paruh awal",row=>row.early?.trades,numeric],
    ["P&L paruh akhir",row=>row.late?.net_pnl,money,true],
    ["Transaksi paruh akhir",row=>row.late?.trades,numeric],
  ];
  const body=$("compareBody");
  body.replaceChildren();
  for(const [label,get,format,signed] of metrics){
    const tr=body.insertRow();
    const th=document.createElement("th");th.scope="row";th.textContent=label;tr.append(th);
    for(const row of r.rows){
      const value=get(row),td=tr.insertCell();td.textContent=format(value);
      if(signed && value!=null && value!==0)td.className=value<0?"minus":"plus";
    }
  }
  comparisonRows=r.rows.map(({early,late,params,...row})=>({
    source:r.source,start:r.start,end:r.end,hour:r.hour,capital:r.capital,
    fee_pct:r.fee_pct,slip_pct:r.slip_pct,candidates:r.candidates,eligible:r.eligible,
    missing_session:missing,missing_warmup:r.excluded.length-missing,
    ...row,params:JSON.stringify(params),early_end:r.early_end,early_days:r.early_days,late_days:r.late_days,
    early_net:early?.net_pnl,early_trades:early?.trades,late_net:late?.net_pnl,late_trades:late?.trades,
    eligible_dates:r.eligible_dates.join(";"),excluded_dates:r.excluded.map(item=>item.day+":"+item.reason).join(";")
  }));
}
$("exportComparison").onclick=()=>save(comparisonRows,"trademori-strategy-comparison.csv");
function save(journal,filename){
  if(!journal.length)return;
  const columns=Object.keys(journal[0]);
  const cell=value=>{
    const text=value==null?"":String(value);
    return /[",\r\n]/.test(text)?'"'+text.replaceAll('"','""')+'"':text;
  };
  const table=[columns.map(cell).join(","),...journal.map(t=>columns.map(k=>cell(t[k])).join(","))].join("\r\n");
  const a=document.createElement("a");
  a.href=URL.createObjectURL(new Blob([table],{type:"text/csv"}));
  a.download=filename;a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),1000);
};
function displaySession(r){
  if(session !== r.id){
    $("useAdaptive").checked = r.strategy==="adaptive";
    if(!$("useAdaptive").checked){
      $("strategy").value = r.strategy;
      configureStrategy(r.params);
    }
    $("capital").value = r.config.capital;
    for(const key of ["fee","slip"]) $(key).value = +(r.config[key]*100).toFixed(12);
  }
  show("monitor",!!r.decision);put("decision",r.decision || "");
  running=r.active; session=r.id;
  const feed = r.feed;
  const transports = {connecting:"Menghubungkan",connected:"Terhubung",
                      reconnecting:"Menghubungkan ulang",idle:"Tidak aktif"};
  const qualities = {fresh:"Harga valid",stale:"Harga kedaluwarsa",invalid:"Snapshot tidak valid",
                     waiting:"Menunggu snapshot",unavailable:"Harga tidak tersedia"};
  const transport = feed?.ended_transport ?? feed?.transport;
  const quality = feed?.ended_quote_state ?? feed?.quote_state;
  const last = feed?.ended_transport != null;
  put("feedStatus",feed ? [last?"WebSocket · akhir sesi":"WebSocket order book",
    transports[transport] ?? transport,qualities[quality] ?? quality,
    "Reconnect "+feed.reconnects,"Gagal "+feed.failures].filter(v=>v!=null).join(" · ") : "Status feed tidak tersedia");
  put("feedDetail",feed ? [
    feed.frame_age==null?null:(last?"Usia frame saat berakhir ":"Usia frame ")+fmt(feed.frame_age,1)+" dtk",
    feed.snapshot_age==null?null:"Usia snapshot "+fmt(feed.snapshot_age,1)+" dtk",
    "Valid "+feed.accepted+"/"+feed.frames,
    feed.duplicates?"Duplikat "+feed.duplicates:null,
    feed.rejected?"Ditolak "+feed.rejected:null,
    feed.retry_in!=null?"Reconnect dalam "+fmt(feed.retry_in,1)+" dtk":null,
    quality!=="fresh"&&!last?feed.message:null,
    last&&feed.last_error?feed.last_error:null].filter(v=>v!=null).join(" · ") : "");
  put("paperStrategy",summaryLabel(r)+(r.active?" · Sisa termasuk sekarang "+(r.remaining||1):"")+
      (r.imbalance==null?"":" · Imbalance "+fmt(r.imbalance,3)));
  show("paperStrategy",true);
  put("price",r.bid?yen(r.bid):"—");put("clock",r.updated+" JST");
  put("status",running?(r.position?"Posisi virtual terbuka":"Menunggu sinyal · "+r.count+" candle selesai"):r.unresolved?"Posisi belum terselesaikan":"Sesi selesai");
  put("window",r.start+" – "+r.end+" JST");
  const p=r.position, t=r.trade;
  put("position",p ? fmt(p.units,5)+" BTC · Masuk "+yen(p.entry)+" · Stop "+yen(p.stop)+" · Target "+yen(p.target)+" · Estimasi bersih "+(r.estimate==null?"—":yen(r.estimate,true))
    : t ? t.reason+" · "+fmt(t.qty,5)+" BTC · Fee "+yen(t.fees)+" · Hasil bersih "+yen(t.net,true) : "Tidak ada posisi virtual.");
  $("log").replaceChildren(...r.notes.map(n=>{const el=document.createElement("p");el.textContent=n;return el;}));
  show("savepaper",!!t);
  if(t)$("savepaper").onclick=()=>save([exportTrade(t,r)],"trademori-paper.csv");
  if(r.failure){
    put("status",running?(feed?.transport==="reconnecting"?"Mencoba koneksi ulang…":"Menunggu pemulihan data…"):r.unresolved?"Posisi belum terselesaikan":"Sesi berhenti · periksa pesan kesalahan");
    put("error",r.failure);show("error",true);
  }
  if(running)timer=setTimeout(()=>request("tick"),3000);
}
async function request(action){
  if(busy)return;
  clearTimeout(timer);show("error",false);
  show("diagnostic",false);
  const params=settings(), historical=["test","compare"].includes(action);
  busy=true; update();
  try{
    if(historical){
      historicalView=null;show("history",false);show("compareResults",false);
      show("loading",true);
      if(params.source==="csv"){
        const f=$("csv").files[0];
        if(!f||f.size>5000000)throw Error("Pilih satu file CSV hingga 5 MB.");
        params.csv=await f.text();
      }
      if(action==="compare"){
        delete params.strategy;delete params.params;
        renderComparison(await api(action,params));
        historicalView="compare";show("compareResults",true);
      }else{
        render(await api(action,params),params);
        historicalView="single";show("history",true);
      }
    }else{
      if(action==="start"){
        params.adaptive=$("useAdaptive").checked;
        params.cycles=Number($("cycles").value);
      }
      displaySession(await api(action,{...params,id:session}));
    }
  }catch(e){
    if(action==="tick" && session){
      put("status","Dashboard terputus · mencoba kembali");
      put("price","—");put("feedStatus","Status feed tidak tersedia");put("feedDetail","");
      put("error",readableError(e));show("error",true);
      timer=setTimeout(()=>request("tick"),10000);
      return;
    }
    running=false;
    if(historical){historicalView=null;show("history",false);show("compareResults",false);}
    else {
      show("savepaper",false);show("paperStrategy",false);
      put("status","Sesi tidak aktif");
      put("feedStatus","WebSocket · Tidak aktif");put("feedDetail","");
      put("position","Tidak ada transaksi riil. Sesi gagal atau dibatalkan tanpa penutupan baru.");
      put("price","—"); put("window",""); put("clock","JST"); if(action==="start"){show("monitor",false);$("log").replaceChildren();}
    }
    put("error",readableError(e));show("error",true);
  }finally{show("loading",false);busy=false;update();}
}
$("setup").onsubmit=e=>{e.preventDefault();if(!running)request(paper?"start":"test");};
$("compareButton").onclick=()=>{
  if(paper || running || busy)return;
  // Compare uses default strategy params, not the currently edited fields.
  for(const id of ["capital","fee","slip","hour","days","end"]){
    if(!$(id).reportValidity())return;
  }
  request("compare");
};
async function riskAction(action){
  try {
    const r = await api(action,{});
    const limits = r.reasons.join(" · ") || "Tidak ada blokir pada pemeriksaan ini";
    put("riskSummary", "Realisasi hari ini " + yen(r.day) + " · minggu ini " + yen(r.week)
      + " · drawdown " + yen(r.drawdown) + " · entry " + r.entries + "/3 · " + limits
      + (r.reasons.includes("Halt manual") ? ". Buka blokir melalui CLI setelah pemeriksaan." : ""));
  } catch(e) {
    put("riskSummary","Status belum terkonfirmasi. Periksa jurnal dan terminal.");
  }
}
$("riskCheck").onclick=()=>riskAction("risk");
$("emergency").onclick=()=>{
  if(window.confirm("Hentikan simulasi dan blokir sesi baru sampai dibuka lewat CLI?")) riskAction("halt");
};
$("stop").onclick=()=>request("stop");
window.addEventListener("pagehide",()=>clearTimeout(timer));
window.addEventListener("pageshow",e=>{if(e.persisted)location.reload();});
function readableError(e){
  if(e.name==="TimeoutError")return "Waktu tunggu habis. Coba cek koneksi atau pilih periode historis lebih pendek.";
  if(e.name==="TypeError")return "Server lokal tidak merespons. Pastikan PowerShell masih menjalankan app.py.";
  return e.message;
}
async function checkConnection(action, waiting){
  if(busy || running)return;
  busy=true;update();show("error",false);
  show("diagnostic",true);
  put("diagnostic",waiting);
  try{
    const rows=await api(action,{});
    const title=document.createElement("h2");
    title.textContent=rows.every(item=>item.ok)?"Pemeriksaan berhasil":"Ada pemeriksaan yang belum lulus";
    $("diagnostic").replaceChildren(title,...rows.map(item=>{
      const line=document.createElement("p");
      line.textContent=item.message;
      line.className=item.ok?"plus":"minus";
      return line;
    }));
    if(action==="check-ws" && rows[0]?.feed){
      const f=rows[0].feed;
      const detail=document.createElement("p");
      detail.textContent="Transport: "+f.transport+" · harga: "+f.quote_state+
        " · usia frame: "+(f.frame_age==null?"—":fmt(f.frame_age,1)+" dtk")+
        " · usia snapshot: "+(f.snapshot_age==null?"—":fmt(f.snapshot_age,1)+" dtk");
      $("diagnostic").append(detail);
    }
  }catch(e){
    put("diagnostic",readableError(e));
  }finally{busy=false;update();}
}
$("check").onclick=()=>checkConnection("check","Memeriksa REST: status, harga BTC dan candle GMO Coin…");
$("checkws").onclick=()=>checkConnection("check-ws","Mengamati satu koneksi WebSocket order book selama 20 detik…");

busy=true;
update();
(async()=>{
  try {
    await initStrategies();
    const current=await api("current",{});
    busy=false;
    if(current){tab(true);displaySession(current);update();}
    else request("test");
  } catch(e){
    busy=!strategies.size; update();
    if(busy) put("submit","Muat ulang halaman");
    put("error",readableError(e));show("error",true);
  }
})();
