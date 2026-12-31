"use strict";
(() => {
  let report, revision=0, poll, snapshots=[];
  const form=$("labForm");
  const money=x=>yen(Number(x),true);
  const decimal=x=>x==null?"—":fmt(Number(x),2);
  const sum=(items,fn)=>items.reduce((n,x)=>n+Number(fn(x)),0);
  const label=k=>k==="cash"?"Cash":strategyLabel(k);
  function msg(t,err=false){
    put("labMsg",t);
    $("labMsg").dataset.error=String(err);
  }
  function table(root,headers,rows){
    const wrap=document.createElement("div"), t=document.createElement("table");
    wrap.className="scroll";
    wrap.tabIndex=0;
    const header=t.createTHead().insertRow();
    for(const h of headers){
      const th=document.createElement("th"); th.textContent=h; header.append(th);
    }
    const body=t.createTBody();
    for(const row of rows){
      const tr=body.insertRow();
      for(const value of row){
        const cell=tr.insertCell();
        cell.textContent=value;
        if(/^[-−+]¥/.test(value)) cell.className=value.startsWith("+")?"plus":"minus";
      }
    }
    wrap.append(t); root.replaceChildren(wrap);
  }
  function quality(root,sets){
    root.replaceChildren();
    for(const q of sets){
      const box=document.createElement("details"), summary=document.createElement("summary");
      box.className="card";
      summary.textContent="Kualitas data · "+q.hour+".00 JST · "+q.eligible+"/"+q.candidates+" hari lengkap";
      box.append(summary);
      const p=document.createElement("p");
      p.textContent="Jumlah candle yang bermasalah per tanggal. Hari bursa belum diunduh: "+(q.uncached_exchange_days?.length||0);
      box.append(p);
      if(q.excluded.length){
        const grid=document.createElement("div");
        table(grid,["Tanggal","Pemanasan hilang","Vol. nol","Sesi hilang","Vol. nol"],
          q.excluded.map(x=>[x.day,x.warmup_missing,x.warmup_zero_volume,x.session_missing,x.session_zero_volume]));
        box.append(grid);
      }
      root.append(box);
    }
  }
  function detail(){
    const set=report.results[+$("labHour").value], k=$("labFamily").value;
    const folds=set.folds.filter(f=>f.holdout);
    table($("labFolds"),["Awal uji","Hari valid","Pilihan otomatis","Parameter keluarga","Transaksi","P&L","Stres","DD (%)","PF","Bootstrap negatif"],
      folds.map(f=>{
        const x=f.holdout[k], c=x.configuration;
        const params=c?Object.entries(c.params).map(([a,b])=>a+"="+b).join(", ")+" · SL/TP "+decimal(+c.stop*100)+"/"+decimal(+c.target*100)+"%":"Bawaan";
        return [f.test_start,f.test_days,label(f.selected),params+(x.qualified===false?" · sampel kecil":""),x.trades,money(x.net_pnl),
          money(x.stress_net),decimal(x.drawdown),decimal(x.profit_factor),x.bootstrap?decimal(100*x.bootstrap.negative_paths/x.bootstrap.paths)+"%":"—"];
      }));
    table($("labRegime"),["Strategi","Naik","Datar","Turun"],[[label(k),
      ...["up","flat","down"].map(r=>money(sum(folds,f=>f.holdout[k].regime_net[r])))]]);
  }
  function renderHour(){
    const set=report.results[+$("labHour").value], fs=set.folds.filter(f=>f.holdout);
    const values=[0];
    for(const f of fs) values.push(values.at(-1)+Number(f.selected_net));
    put("labNet",money(values.at(-1)));
    chart(values,"labChart");
    put("labFrom",fs[0].test_start); put("labTo",fs.at(-1).test_end);
    const stats=$("labStats"); stats.replaceChildren();
    for(const [key,val] of [["Hari lengkap",set.valid.length+"/"+report.settings.days],["Periode diuji",fs.length+"/"+set.folds.length],
      ["Pilihan cash",fs.filter(f=>f.selected==="cash").length],["Hari uji valid",sum(fs,f=>f.test_days)]]){
      const item=document.createElement("div"), b=document.createElement("b");
      b.textContent=val; item.append(key,b); stats.append(item);
    }
    const family=$("labFamily"), old=family.value;
    family.replaceChildren(...Object.keys(fs[0].holdout).map(k=>new Option(label(k),k)));
    if(Object.hasOwn(fs[0].holdout,old)) family.value=old;
    if(set.coverage) quality($("labCoverage"),[set.coverage]);
    else put("labCoverage","Rincian kualitas belum tersedia untuk laporan lama. Jalankan audit cache.");
    detail();
  }
  function display(data){
    if(!data?.settings || !Array.isArray(data.results) || !data.results.length ||
       !data.results.every(s=>s.folds?.some(f=>f.holdout))) throw Error("Format laporan tidak valid.");
    report=data;
    const a=data.settings, c=data.execution;
    put("labCaption","v"+data.version+" · "+a.train+" hari latihan / "+a.test+" hari uji · "+(a.optimize?"Optimasi":"Bawaan"));
    put("labSettings","Modal "+yen(+a.capital)+" · fee "+decimal(c?100*Number(c.fee):a.fee)+"% ("+
      (c?.fee_rounding==="exact"?"presisi":"pembulatan naik")+") · slippage "+a.slip+"% · spread "+(a.spread||0)+
      "% · cadangan "+(a.reserve||0)+" hari · sisa "+data.results[0].unused_tail+" hari");
    $("labHour").replaceChildren(...data.results.map((s,i)=>new Option(s.hour+".00",i)));
    const rows=[];
    for(const s of data.results){
      const fs=s.folds.filter(f=>f.holdout);
      for(const k of Object.keys(fs[0].holdout)){
        const v=fs.map(f=>f.holdout[k]), n=sum(v,x=>x.trades), net=sum(v,x=>x.net_pnl);
        const loss=sum(v,x=>x.gross_loss);
        rows.push([s.hour+".00",label(k),n,n?decimal(100*sum(v,x=>x.wins)/n)+"%":"—",money(net),
          money(sum(v,x=>x.fees)),money(sum(v,x=>x.stress_net)),n?money(net/n):"—",
          loss?decimal(sum(v,x=>x.gross_profit)/loss):"—",decimal(Math.max(...v.map(x=>+x.drawdown)))+"%"]);
      }
    }
    table($("labMatrix"),["JST","Strategi","Transaksi","Menang","P&L","Fee","Stres","Rerata","PF","DD maks. per periode"],rows);
    renderHour(); show("labReport",true); $("labExport").disabled=false;
  }
  async function load(id){
    const rev=++revision;
    try{
      const data=await api("lab/catalog",{id:Number(id)});
      if(rev===revision){display(data); msg("Eksperimen #"+id+" · akhir "+data.settings.end);}
    }catch(e){if(rev===revision) msg(e.message,true);}
  }
  function rules(){
    const r=snapshots.find(x=>x.id===Number($("labRules").value));
    put("labRuleNote",r?"Minimum "+r.minOrderSize+" BTC · step "+r.sizeStep+" · tick ¥"+r.tickSize+
      " · maker "+decimal(+r.makerFee*100)+"% (referensi) · taker "+decimal(+r.takerFee*100)+"% menggantikan fee manual.":"Mode manual · step 0,00001 BTC, tanpa pembulatan tick.");
  }
  async function refresh(id){
    const rev=++revision;
    const c=await api("lab/catalog",{});
    if(rev!==revision)return;
    const select=$("labSaved"), prior=id||Number(select.value);
    select.replaceChildren(...c.items.map(x=>new Option("#"+x.id+" · "+x.at.slice(0,19),x.id)));
    if(c.items.some(x=>x.id===prior))select.value=prior;
    snapshots=c.rules;
    const old=$("labRules").value;
    $("labRules").replaceChildren(new Option("Manual",""),...c.rules.map(x=>new Option("#"+x.id+" · "+x.at.slice(0,16),x.id)));
    if(old) $("labRules").value=old;
    rules();
    if(!form.elements.end.value) form.elements.end.value=c.last||new Date(Date.now()-21*3600000-60000).toISOString().slice(0,10);
    if(select.value) await load(select.value);
    else $("labSetup").open=true;
  }
  async function check(initial=false){
    clearTimeout(poll);
    const s=await api("lab/status",{});
    const active=s.status==="running";
    for(const b of form.querySelectorAll("button")) b.disabled=active;
    if(active){
      msg("Proses "+s.action+" sedang berjalan. Kamu bisa kembali ke tab ini nanti.");
      poll=setTimeout(()=>check().catch(fail),1500);
    }else if(s.status==="error")msg(s.message,true);
    else if(s.bench){
      const b=s.bench;
      put("benchTitle",b.mode+" · "+b.duration+" jam · "+b.days.length+" tanggal bersama · ¥ per hasil");
      table($("benchTable"),["JST","Transaksi","Menang","Tanpa biaya","Fee","Slippage","Spread","Tick","Bersih"],
        b.rows.map(r=>[r.hour,r.trades,r.wins,...["zero_cost","fees","slip_cost","spread_cost","tick_cost","net"].map(k=>money(r[k]))]));
      $("benchDownload").onclick=()=>{
        const a=document.createElement("a");
        a.href=URL.createObjectURL(new Blob([JSON.stringify(b)],{type:"application/json"}));
        a.download="trademori-validation.json"; a.click(); setTimeout(()=>URL.revokeObjectURL(a.href),1000);
      };
      show("benchBox",true);msg("Validasi selesai. Unduh hasil sebelum memulai pekerjaan berikutnya.");
    }
    else if(s.audit){quality($("labAudit"),s.audit);msg("Audit terakhir selesai. Buka rincian tiap jam.");}
    else if(!initial && s.status==="done"){
      await refresh(s.action==="run"?s.id:null);
      if(s.action==="rules-fetch"){$("labRules").value=s.id; rules();}
      msg(s.message+(s.action==="run"?" Eksperimen #"+s.id:""));
    }
  }
  function fail(e){msg(e.message,true); for(const b of form.querySelectorAll("button")) b.disabled=false;}
  form.onsubmit=async e=>{
    e.preventDefault();
    const a=Object.fromEntries(new FormData(form));
    show("benchBox",false);
    a.duration=Number(a.duration);
    a.action=e.submitter.value;
    a.hours=a.hours.split(",").map(Number);
    for(const k of ["train","test","reserve","minimum","days"]) a[k]=Number(a[k]);
    a.rules=Number(a.rules)||null; a.optimize=!!a.optimize; a.exact=!!a.exact;
    $("labAudit").replaceChildren();
    try{await api("lab/start",a); await check();}catch(err){fail(err);}
  };
  $("labtab").onclick=async()=>{
    show("workspace",false); show("archive",false); show("lab",true);
    for(const id of ["labtab","archivetab","papertab","backtab"]) $(id).setAttribute("aria-pressed",id==="labtab");
    put("title","Research Lab");
    try{await refresh(); await check(true);}catch(e){fail(e);}
  };
  $("labSaved").onchange=e=>load(e.target.value);
  $("labRules").onchange=rules;
  $("labRefresh").onclick=()=>refresh().then(()=>check(true)).catch(fail);
  $("labHour").onchange=renderHour; $("labFamily").onchange=detail;
  $("labImport").onchange=async e=>{
    const file=e.target.files[0]; if(!file)return;
    ++revision;
    try{
      if(file.size>20000000)throw Error();
      display(JSON.parse(await file.text()));
      $("labSaved").selectedIndex=-1; msg("File lokal · "+file.name+" · tidak disimpan ke server.");
    }catch{show("labReport",false);$("labExport").disabled=true;msg("JSON tidak valid atau melebihi 20 MB.",true);}
    e.target.value="";
  };
  $("labExport").onclick=()=>{
    const a=document.createElement("a");
    a.href=URL.createObjectURL(new Blob([JSON.stringify(report)],{type:"application/json"}));
    a.download="trademori-research.json"; a.click(); setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  };
})();
