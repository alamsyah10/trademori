"use strict";

(() => {
  const states = {
    running: "Berjalan", completed: "Selesai", stopped: "Dihentikan",
    interrupted: "Terputus", unresolved: "Belum terselesaikan"
  };
  const trades = {open: "Terbuka", closed: "Tertutup", unresolved: "Tanpa harga keluar"};
  const money = (value, signed=false) => value == null ? "—" : yen(Number(value), signed);
  const time = value => value ? value.slice(0,19).replace("T"," ") : "—";
  const percent = value => fmt(Number(value)*100, 6)+"%";
  const element = (tag, text) => {
    const node = document.createElement(tag);
    if(text != null) node.textContent = text;
    return node;
  };
  let applied = {}, page = 1, revision = 0, detailRevision = 0;

  async function read(path, params={}, csv=false) {
    const response = await fetch("/api/sessions"+path+"?"+new URLSearchParams(params), {
      headers: {"X-Session": document.querySelector('meta[name="token"]').content},
      signal: AbortSignal.timeout(15000)
    });
    if(!response.ok) throw Error((await response.json()).error || "Riwayat tidak tersedia.");
    return csv ? response.blob() : response.json();
  }

  function summary(stats) {
    const curve = stats.curve;
    put("appliedStrategy",applied.strategy ? strategyLabel(applied.strategy) : "SEMUA STRATEGI");
    put("sessionCount",stats.total);
    put("closedCount",stats.closed);
    put("outcomes",[stats.wins,stats.losses,stats.flat].join(" / "));
    put("unresolvedCount",stats.unresolved);
    put("averages",money(stats.avg_win,true)+" / "+money(stats.avg_loss));
    put("winRate",stats.win_rate == null ? "—" : fmt(+stats.win_rate)+"%");
    put("factor",stats.profit_factor == null ? "—" : fmt(+stats.profit_factor));
    put("net",money(stats.net_pnl,true));
    put("period",applied.start || applied.end ?
      (applied.start || "Awal")+" – "+(applied.end || "Kini") : "Semua tanggal");
    show("pnlChart",curve.length);
    show("pnlLabels",curve.length);
    show("noExits",!curve.length);
    if(curve.length) {
      chart([0,...curve.map(point=>Number(point.pnl))],"pnlChart");
      put("lastExit","Keluar terakhir · "+time(curve.at(-1).at)+" JST");
    }
  }

  function table(data) {
    $("sessions").replaceChildren();
    for(const item of data.items) {
      const row = $("sessions").insertRow();
      const values = [time(item.created_at),strategyLabel(item.strategy_name),states[item.status],
        trades[item.trade_status] || "Tanpa transaksi",money(item.net_pnl,true),money(item.final_balance)];
      for(const value of values) row.insertCell().textContent = value;
      row.cells[4].className = item.net_pnl > 0 ? "plus" : item.net_pnl < 0 ? "minus" : "";
      const button = element("button","Lihat");
      button.className = "link";
      button.setAttribute("aria-label","Lihat sesi "+time(item.created_at));
      row.insertCell().append(button);
      row.onclick = () => openDetail(item.id);
    }
    put("selection",(states[applied.status] || "Semua status")+" · "+data.stats.total+
      " sesi. Statistik dan CSV mencakup semua halaman hasil filter.");
    put("pageLabel",page+" / "+data.pages);
    $("prevPage").disabled = page <= 1;
    $("nextPage").disabled = page >= data.pages;
  }

  function message(text) {
    put("archiveMessage",text);
    show("archiveMessage",Boolean(text));
  }

  async function load(filters, number=1) {
    const requestId = ++revision;
    message("Membaca jurnal simulasi…");
    show("report",false);
    try {
      const data = await read("",{...filters,page:number});
      if(requestId !== revision) return;
      applied = filters;
      page = data.page;
      if(!data.stats.total) {
        message(Object.values(applied).some(Boolean) ? "Tidak ada sesi yang cocok. Coba atur ulang filter." :
          "Belum ada riwayat. Mulai sesi di Simulasi langsung untuk mencatatnya di sini.");
        return;
      }
      summary(data.stats);
      table(data);
      message("");
      show("report",true);
    } catch(error) {
      if(requestId === revision) message(readableError(error));
    }
  }

  function fields(title, pairs) {
    const list = element("dl");
    for(const [name,value] of pairs) {
      const line = element("div");
      line.append(element("dt",name),element("dd",value ?? "—"));
      list.append(line);
    }
    $("detailBody").append(element("h3",title),list);
  }

  async function openDetail(id) {
    const requestId = ++detailRevision;
    put("detailBody","Membaca detail sesi…");
    $("sessionDetail").showModal();
    $("sessionDetail").scrollTop = 0;
    try {
      const s = await read("/"+id);
      if(requestId !== detailRevision) return;
      const t = s.trade, cfg = s.strategy_config;
      $("detailBody").replaceChildren();
      fields("Sesi · JST",[
        ["Status",states[s.status]],["Mulai",time(s.created_at)],["Berakhir",time(s.ended_at)],
        ["Alasan",s.end_reason],["Modal awal",money(s.initial_balance)],["Saldo akhir",money(s.final_balance)]
      ]);
      fields("Pengaturan",[
        ["Strategi",strategyLabel(s.strategy_name)],
        ...strategyFields(s.strategy_name,cfg.params),
        ["Pemanasan",(cfg.warmup ?? 0)+" candle"],
        ["Jendela",time(s.window_start)+" – "+time(s.window_end)],
        ["Fee / slippage per sisi",percent(cfg.fee)+" / "+percent(cfg.slip)],
        ["Risiko",percent(cfg.risk)],["Stop / target",percent(cfg.stop)+" / "+percent(cfg.target)],
        ["Ukuran lot",cfg.step+" BTC"]
      ]);
      if(t) {
        fields("Transaksi · "+trades[t.status],[
          ["Masuk",time(t.entry_at)],["Harga masuk",money(t.entry_price)],["Jumlah",t.quantity+" BTC"],
          ["Stop / target",money(t.stop_price)+" / "+money(t.target_price)],
          ["Risiko terencana",money(t.planned_loss)],["Keluar",time(t.exit_at)],
          ["Harga keluar",money(t.exit_price)],["Alasan keluar",t.exit_reason],
          ["Total fee",money(t.fees)],["P&L bersih",money(t.net_pnl,true)]
        ]);
      } else $("detailBody").append(element("p","Tanpa transaksi."));
      const list = element("ol");
      for(const event of s.events) {
        const item = element("li");
        item.append(element("small",time(event.created_at)+" JST · "+event.event_type),
          element("p",event.message));
        list.append(item);
      }
      $("detailBody").append(element("h3","Aktivitas sesi"),list);
    } catch(error) {
      if(requestId === detailRevision) put("detailBody",readableError(error));
    }
  }

  const selected = () => Object.fromEntries(new FormData($("filters")));
  $("archivetab").onclick = () => {
    show("lab",false); $("labtab").setAttribute("aria-pressed",false);
  show("workspace",false);
    show("archive",true);
    for(const id of ["backtab","papertab","archivetab"]) {
      $(id).setAttribute("aria-pressed",id === "archivetab");
    }
    put("title","Riwayat & Analitik");
    load(selected());
  };
  $("filters").onsubmit = event => { event.preventDefault(); load(selected()); };
  $("filters").onreset = () => load({});
  $("prevPage").onclick = () => load(applied,page-1);
  $("nextPage").onclick = () => load(applied,page+1);
  $("downloadArchive").onclick = async () => {
    const requestId = revision;
    $("downloadArchive").disabled = true;
    try {
      const link = element("a");
      link.href = URL.createObjectURL(await read(".csv",applied,true));
      link.download = "trademori-sessions.csv";
      link.click();
      setTimeout(()=>URL.revokeObjectURL(link.href),1000);
      if(requestId === revision) message("");
    } catch(error) {
      if(requestId === revision) message(readableError(error));
    } finally {
      $("downloadArchive").disabled = false;
    }
  };
})();
