// Aba "Jogos": placar do dia (ESPN e API oficial da EuroLeague, lidas direto pelo navegador) com as apostas do radar em cada jogo.
// Não usa cota da Cloudflare nem da The Odds API. Se a fonte falhar, os jogos com aposta continuam aparecendo pela planilha.
const Jogos = (() => {
  const API = "https://site.api.espn.com/apis/site/v2/sports/", EL = "https://api-live.euroleague.net/v2/competitions/E/seasons/E";
  // mesma lista de analista.ESPN (sem MMA)
  const LIGAS = {basketball_nba: ["basketball/nba", "NBA"], soccer_epl: ["soccer/eng.1", "Premier League"], soccer_spain_la_liga: ["soccer/esp.1", "La Liga"],
    soccer_italy_serie_a: ["soccer/ita.1", "Serie A (Itália)"], soccer_germany_bundesliga: ["soccer/ger.1", "Bundesliga"], soccer_france_ligue_one: ["soccer/fra.1", "Ligue 1"],
    soccer_uefa_champs_league: ["soccer/uefa.champions", "Champions League"], soccer_uefa_europa_league: ["soccer/uefa.europa", "Europa League"],
    soccer_uefa_europa_conference_league: ["soccer/uefa.europa.conf", "Conference League"], soccer_brazil_campeonato: ["soccer/bra.1", "Brasileirão"],
    soccer_brazil_serie_b: ["soccer/bra.2", "Brasileirão Série B"], soccer_brazil_copa_do_brasil: ["soccer/bra.copa_do_brazil", "Copa do Brasil"],
    soccer_conmebol_copa_libertadores: ["soccer/conmebol.libertadores", "Libertadores"], soccer_portugal_primeira_liga: ["soccer/por.1", "Primeira Liga (Portugal)"],
    soccer_netherlands_eredivisie: ["soccer/ned.1", "Eredivisie"], soccer_turkey_super_league: ["soccer/tur.1", "Süper Lig"], soccer_belgium_first_div: ["soccer/bel.1", "Pro League (Bélgica)"],
    soccer_efl_champ: ["soccer/eng.2", "Championship"], soccer_spl: ["soccer/sco.1", "Premiership (Escócia)"], soccer_germany_bundesliga2: ["soccer/ger.2", "2. Bundesliga"],
    soccer_usa_mls: ["soccer/usa.1", "MLS"], soccer_argentina_primera_division: ["soccer/arg.1", "Argentina"], soccer_mexico_ligamx: ["soccer/mex.1", "Liga MX"],
    soccer_fa_cup: ["soccer/eng.fa", "FA Cup"], soccer_england_efl_cup: ["soccer/eng.league_cup", "Copa da Liga Inglesa"], soccer_spain_copa_del_rey: ["soccer/esp.copa_del_rey", "Copa do Rei"],
    soccer_italy_coppa_italia: ["soccer/ita.coppa_italia", "Copa da Itália"], soccer_germany_dfb_pokal: ["soccer/ger.dfb_pokal", "Copa da Alemanha"],
    soccer_france_coupe_de_france: ["soccer/fra.coupe_de_france", "Copa da França"], soccer_portugal_taca: ["soccer/por.taca.portugal", "Taça de Portugal"],
    soccer_netherlands_knvb_beker: ["soccer/ned.cup", "Copa da Holanda"]};
  const MADRUGADA = ["basketball_nba", "soccer_usa_mls", "soccer_mexico_ligamx", "soccer_argentina_primera_division", "soccer_brazil_campeonato", "soccer_brazil_serie_b", "soccer_conmebol_copa_libertadores"];
  let dia = 0, filtro = "todos", esp = "", porLiga = {}, elJogos = [], apostas = [], falhas = 0, cheia = 0, diaLido = "", abertos = new Set(), placares = {}, ocupado = false, pedido = 0, timer = null;

  const pega = async u => { const r = await fetch(u, {credentials: "omit", referrerPolicy: "no-referrer", signal: AbortSignal.timeout(15000)}); if (!r.ok) throw Error(r.status); return r.json(); };
  const n0 = x => Number(x) || 0, num = x => String(Math.round(x * 100) / 100).replace(".", ",");
  const alvo = () => somaDias(dia), vizinho = (d, n) => new Date(Date.parse(d + "T12:00:00Z") + n * 864e5).toISOString().slice(0, 10);

  // ---------- leitura das fontes, tudo no mesmo formato
  function daEspn(ev, sk) {
    const c = ev.competitions[0], s = ev.status || c.status, t = s.type, bas = sk.startsWith("basketball");
    const time = lado => { const x = c.competitors.find(k => k.homeAway === lado);
      return {id: x.team.id, nome: x.team.displayName, logo: x.team.logo || "", pts: n0(x.score), per: (x.linescores || []).map(l => n0(l.value ?? l.displayValue)),
        st: Object.fromEntries((x.statistics || []).map(k => [k.name, k.displayValue]))}; };
    const casa = time("home"), fora = time("away"), meio = t.name === "STATUS_HALFTIME", fimQ = t.name === "STATUS_END_PERIOD";
    const parado = /POSTPONED|CANCELED|SUSPENDED|ABANDONED|DELAYED/.test(t.name);
    const est = parado ? "parado" : t.state;
    const txt = parado ? ({STATUS_POSTPONED: "Adiado", STATUS_CANCELED: "Cancelado"}[t.name] || "Paralisado") : est === "post" ? "Fim" : est === "pre" ? "" : meio ? "Intervalo"
      : bas ? (s.period > 4 ? "Prorrogação" : s.period + "º quarto") + (fimQ ? " · fim" : " · " + s.displayClock) : s.displayClock;
    const gols = bas ? [] : (c.details || []).filter(d => d.scoringPlay && !d.shootout).map(d => ({min: d.clock.displayValue, casa: d.team.id === casa.id, nome: ((d.athletesInvolved || [])[0] || {}).shortName || "Gol", contra: d.ownGoal, pen: d.penaltyKick}));
    return {id: "e" + ev.id, sk, liga: LIGAS[sk][1], bas, ini: +new Date(ev.date), est, txt, casa, fora, gols, extra: !bas && s.period > 2, fimPer: est === "post" ? 99 : est === "in" ? s.period - (meio || fimQ ? 0 : 1) : 0};
  }
  function daEuro(g) {
    const time = x => { const p = x.partials || {}; return {nome: x.club.name, logo: (x.club.images || {}).crest || "", pts: n0(x.score), per: [1, 2, 3, 4].map(i => n0(p["partials" + i])), st: {}}; };
    return {id: "l" + g.gameCode, cod: g.gameCode, sk: "basketball_euroleague", liga: "EuroLeague", bas: true, ini: +new Date(g.utcDate), est: g.played ? "post" : "pre", txt: g.played ? "Fim" : "", casa: time(g.local), fora: time(g.road), gols: [], fimPer: g.played ? 99 : 0};
  }
  async function euroVivo(j, ano) {  // placar oficial durante o jogo (a lista geral só traz o resultado no fim)
    if (j.est === "post" || Date.now() < j.ini - 6e4 || Date.now() > j.ini + 4 * 36e5) return;
    try {
      const h = await pega(`https://live.euroleague.net/api/Header?gamecode=${j.cod}&seasoncode=E${ano}`);
      const per = l => { const ac = [1, 2, 3, 4].map(i => n0(h[`ScoreQuarter${i}${l}`])); return ac.map((v, i) => Math.max(0, v - (i ? ac[i - 1] : 0))); };
      const min = parseInt(h.GameTime) || 0, q = min >= 40 ? 4 : Math.floor(min / 10) + 1;
      if (!h.Live && !n0(h.ScoreA) && !n0(h.ScoreB)) return;
      j.casa.pts = n0(h.ScoreA); j.fora.pts = n0(h.ScoreB); j.casa.per = per("A"); j.fora.per = per("B");
      const acabou = !h.Live && min >= 40 && j.casa.pts !== j.fora.pts;
      j.est = acabou ? "post" : "in"; j.fimPer = acabou ? 99 : q - 1;
      j.txt = acabou ? "Fim" : min >= 40 ? "Fim do tempo normal" : min && /^0?0:00$/.test(h.RemainingPartialTime) ? (min === 20 ? "Intervalo" : `Fim do ${q - 1}º quarto`) : q + "º quarto" + (h.RemainingPartialTime ? " · " + h.RemainingPartialTime : "");
    } catch (e) { falhas++; }
  }
  async function lerEuro(d) {
    const a = +d.slice(0, 4), ano = +d.slice(5, 7) >= 8 ? a : a - 1;
    if (!elJogos.length || elJogos.ano !== ano || Date.now() - elJogos.t > 6e5) {
      const l = ((await pega(EL + ano + "/games?v=jogos")).data || []).filter(g => g.utcDate); l.ano = ano; l.t = Date.now(); elJogos = l;
    }
    const js = elJogos.filter(g => diaBR(g.utcDate) === d).map(daEuro);
    await Promise.all(js.map(j => euroVivo(j, ano)));
    return js;
  }
  async function ler(tudo) {
    const d = alvo(), meu = ++pedido, novo = tudo || diaLido !== d ? {} : {...porLiga}; let ruins = 0;
    const quente = sk => (porLiga[sk] || []).some(j => j.est === "in" || (j.est === "pre" && j.ini - Date.now() < 6e5));
    const skis = Object.keys(LIGAS).filter(sk => tudo || diaLido !== d || quente(sk)), fila = [...skis];
    const um = async () => { for (let sk; (sk = fila.shift());) {
      try {
        const ds = MADRUGADA.includes(sk) ? [vizinho(d, -1), d] : [d];
        const evs = (await Promise.all(ds.map(x => pega(`${API}${LIGAS[sk][0]}/scoreboard?dates=${x.replace(/-/g, "")}`)))).flatMap(r => r.events || []);
        novo[sk] = [...new Map(evs.map(e => [e.id, e])).values()].flatMap(e => { try { return [daEspn(e, sk)]; } catch (x) { return []; } });
      } catch (e) { ruins++; if (diaLido === d && porLiga[sk]) novo[sk] = porLiga[sk]; }
    } };
    await Promise.all([...Array(6)].map(um).concat((tudo || diaLido !== d || quente("basketball_euroleague"))
      ? lerEuro(d).then(x => { novo.basketball_euroleague = x; }).catch(() => { ruins++; if (diaLido === d) novo.basketball_euroleague = porLiga.basketball_euroleague || []; }) : []));
    if (meu !== pedido) return false;  // trocou de dia no meio: vale o pedido mais novo
    porLiga = novo; falhas = ruins; diaLido = d; if (tudo) cheia = Date.now();
    return true;
  }

  // ---------- aposta x jogo (nomes variam entre as fontes)
  const STOP = new Set("fc cf afc sc ac as ss sv fk cd ud rc bc sk club de the and cfc".split(" "));
  const APELIDO = {milano: "milan", munchen: "munich", bayern: "bayern"};
  const toks = s => { const t = String(s).normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9 ]/g, " ").split(/\s+/).filter(Boolean).map(x => APELIDO[x] || x), f = t.filter(x => !STOP.has(x)); return f.length ? f : t; };
  const par = t => { const s = t.join(" "), o = []; for (let i = 0; i < s.length - 1; i++) o.push(s.slice(i, i + 2)); return o; };
  function sim(a, b) {
    const x = toks(a), y = toks(b); if (x.join(" ") === y.join(" ")) return 1;
    const p = par(x), q = par(y), r = [...q]; let k = 0; for (const g of p) { const i = r.indexOf(g); if (i >= 0) { k++; r.splice(i, 1); } }
    const dice = p.length + q.length ? 2 * k / (p.length + q.length) : 0, com = x.filter(t => y.includes(t)).length / Math.min(x.length, y.length);
    return Math.max(dice, .4 * dice + .6 * com);
  }
  function achar(p, js) {
    let m = null, nota = 0;
    for (const j of js) {
      if (j.sk !== p.sport_key || Math.abs(j.ini - new Date(p.inicio)) > 3 * 36e5) continue;
      const a = sim(p.casa_time, j.casa.nome), b = sim(p.fora_time, j.fora.nome);
      if (Math.max(a, b) >= .6 && Math.min(a, b) >= .15 && a + b >= .95 && a + b > nota) { nota = a + b; m = j; }
    }
    return m;
  }

  // ---------- como a aposta está com o placar de agora: {c: "ok" | "bad" | "", t: texto, fim: já decidida}
  function linhaTotal(v, lado, l, acabou, un) {
    const passa = Math.floor(l) + 1 - v;  // quanto falta para passar da linha
    un = un[passa === 1 ? 0 : 1];
    if (lado === "Over") return v > l ? {c: "ok", t: `já passou: ${num(v)}`, fim: true} : acabou ? {c: v === l ? "" : "bad", t: `fechou em ${num(v)}`, fim: true} : {c: "", t: `${num(v)} agora · ${passa === 1 ? "falta" : "faltam"} ${passa} ${un}`};
    return v > l ? {c: "bad", t: `estourou: ${num(v)}`, fim: true} : acabou ? {c: v === l ? "" : "ok", t: `fechou em ${num(v)}`, fim: true} : {c: "ok", t: `${num(v)} agora · estoura com mais ${passa} ${un}`};
  }
  function avaliar(p, j) {
    if (!j || !["in", "post"].includes(j.est) || j.extra) return null;
    const m = p.mercado, s = p.selecao, acabou = j.est === "post", gc = j.casa.pts, gf = j.fora.pts, i = s.lastIndexOf(" "), l = parseFloat(s.slice(i + 1)), resto = s.slice(0, i);
    const k = resto.lastIndexOf(" "), lado = resto.slice(k + 1), qual = t => t === p.casa_time ? "casa" : t === p.fora_time ? "fora" : sim(t, p.casa_time) >= sim(t, p.fora_time) ? "casa" : "fora";
    const un = j.bas ? ["pt", "pts"] : ["gol", "gols"];
    if (m === "h2h") {
      if (s === "Draw") return {c: gc === gf ? "ok" : "bad", t: gc === gf ? "empatado" : "não está empatado", fim: acabou};
      const d = qual(s) === "casa" ? gc - gf : gf - gc;
      return {c: d > 0 ? "ok" : d < 0 || !j.bas || acabou ? "bad" : "", t: d > 0 ? `vencendo por ${d}` : d < 0 ? `perdendo por ${-d}` : "empatado", fim: acabou};
    }
    if (m === "btts") { const a = gc > 0 && gf > 0; return a ? {c: s === "Sim" ? "ok" : "bad", t: "os dois já marcaram", fim: true} : {c: s === "Sim" ? (acabou ? "bad" : "") : "ok", t: "ainda não marcaram os dois", fim: acabou}; }
    if (m === "spreads") { const d = (qual(resto) === "casa" ? gc - gf : gf - gc) + l; return {c: d > 0 ? "ok" : d < 0 ? "bad" : "", t: d > 0 ? `cobrindo por ${num(d)}` : d < 0 ? `faltam ${num(-d)} para cobrir` : "no limite (devolve)", fim: acabou}; }
    if (m === "totals") return linhaTotal(gc + gf, resto, l, acabou, un);
    if (m === "gols_time") return linhaTotal(j[qual(resto.slice(0, k))].pts, lado, l, acabou, un);
    const E = {escanteios: ["wonCorners", ["escanteio", "escanteios"]], chutes_gol: ["shotsOnTarget", ["chute no gol", "chutes no gol"]], finalizacoes: ["totalShots", ["finalização", "finalizações"]]}[m.replace(/_time$/, "")];
    if (E && !m.includes("_1t")) {
      const v = x => j[x].st[E[0]]; if (v("casa") === undefined || v("fora") === undefined) return null;
      return m.endsWith("_time") ? linhaTotal(n0(v(qual(resto.slice(0, k)))), lado, l, acabou, E[1]) : linhaTotal(n0(v("casa")) + n0(v("fora")), resto, l, acabou, E[1]);
    }
    if (m.startsWith("pontos_")) {
      const de = m.endsWith("_time"), per = m.replace("pontos_", "").replace(/_?time$/, ""), idx = {"": null, "1t": [0, 1], q1: [0], q2: [1], q3: [2], q4: [3]}[per];
      if (idx === undefined) return null;
      const v = x => idx ? idx.reduce((a, q) => a + n0(j[x].per[q]), 0) : j[x].pts, fechou = idx ? j.fimPer > Math.max(...idx) : acabou;
      if (idx && !fechou && j.fimPer < idx[0]) return {c: "", t: "o período ainda não começou"};
      return de ? linhaTotal(v(qual(resto.slice(0, k))), lado, l, fechou, un) : linhaTotal(v("casa") + v("fora"), resto, l, fechou, un);
    }
    return null;
  }

  // ---------- tela
  const hm = t => new Date(t).toLocaleTimeString("pt-BR", {hour: "2-digit", minute: "2-digit", timeZone: "America/Sao_Paulo"});
  function daPlanilha(p) {  // jogo com aposta que nenhuma fonte de placar tem (copas, tênis)
    const m = /^(\d+) x (\d+)/.exec(p.placar || ""), pend = p.resultado === "pendente", ini = +new Date(p.inicio);
    return {id: "p" + p.evento_id, sk: p.sport_key, liga: p.liga, bas: p.esporte === "Basquete", esporte: p.esporte, ini, est: !pend ? "post" : ini > Date.now() ? "pre" : "sem", txt: pend ? "Sem placar ao vivo" : "Fim",
      casa: {nome: p.casa_time, logo: "", pts: m ? m[1] : "–", per: [], st: {}}, fora: {nome: p.fora_time, logo: "", pts: m ? m[2] : "–", per: [], st: {}}, gols: [], bets: [], fimPer: 0};
  }
  function montar() {
    const d = alvo(), todos = Object.values(porLiga).flat(); todos.forEach(j => { j.bets = []; });
    const soltos = {};
    for (const p of apostas) {
      const dif = Math.abs(Date.parse(diaBR(p.inicio)) - Date.parse(d)); if (!(dif <= 864e5)) continue;
      const j = achar(p, todos); if (j) j.bets.push(p); else if (!dif) (soltos[p.evento_id] ||= daPlanilha(p)).bets.push(p);
    }
    return todos.filter(j => diaBR(j.ini) === d || (dia === 0 && j.est === "in")).concat(Object.values(soltos));
  }
  const situacao = (p, j) => {
    if (p.resultado !== "pendente") return {c: VIT.includes(p.resultado) ? "ok" : DER.includes(p.resultado) ? "bad" : "", t: `${p.resultado} · ${brl(p.lucro)}`, fim: true, pago: true};
    return avaliar(p, j) || {c: "", t: j.est === "pre" ? "aguardando o jogo" : "sem leitura ao vivo"};
  };
  const EST_FUT = [["possessionPct", "Posse (%)"], ["totalShots", "Finalizações"], ["shotsOnTarget", "Chutes ao gol"], ["wonCorners", "Escanteios"], ["foulsCommitted", "Faltas"]];
  const EST_BAS = [["fieldGoalPct", "Arremessos (%)"], ["threePointPct", "3 pontos (%)"], ["freeThrowPct", "Lances livres (%)"], ["rebounds", "Rebotes"], ["assists", "Assistências"]];
  function detalhe(j) {
    let h = "";
    if (j.bas && j.casa.per.length && j.est !== "pre") {
      const n = Math.max(j.casa.per.length, j.fora.per.length), cab = [...Array(n)].map((_, i) => `<th>${i < 4 ? i + 1 + "º" : "PR"}</th>`).join("");
      const lin = t => `<tr><td>${esc(t.nome)}</td>${[...Array(n)].map((_, i) => `<td>${t.per[i] ?? "–"}</td>`).join("")}<td><b>${t.pts}</b></td></tr>`;
      h += `<div class="jtw"><table class="jper"><thead><tr><th></th>${cab}<th>Total</th></tr></thead><tbody>${lin(j.casa)}${lin(j.fora)}</tbody></table></div>`;
    }
    if (j.gols.length) h += `<ul class="jgols">${j.gols.map(g => `<li class="${g.casa ? "" : "f"}">⚽ ${esc(g.min)} ${esc(g.nome)}${g.contra ? " (contra)" : g.pen ? " (pênalti)" : ""}</li>`).join("")}</ul>`;
    const est = j.est === "pre" ? [] : (j.bas ? EST_BAS : EST_FUT).filter(([k]) => j.casa.st[k] !== undefined && j.fora.st[k] !== undefined);
    h += est.map(([k, nome]) => { const a = n0(j.casa.st[k]), b = n0(j.fora.st[k]), w = a + b ? a / (a + b) * 100 : 50;
      return `<div class="jest"><span>${num(a)}</span><span class="mut">${nome}</span><span>${num(b)}</span><i><i style="width:${w}%"></i></i></div>`; }).join("");
    return (h || `<p class="mut">${j.est === "pre" ? "Os detalhes aparecem quando o jogo começar." : "Sem estatísticas para este jogo."}</p>`)
      + `<a class="jlink" target="_blank" rel="noopener noreferrer" href="https://www.flashscore.com.br/${j.esporte === "Tênis" ? "tenis/" : j.bas ? "basquete/" : ""}">Abrir o Resultados ↗</a>`;
  }
  function cartao(j) {
    const antes = placares[j.id], agora = j.casa.pts + "-" + j.fora.pts, mudou = antes !== undefined && antes !== agora && j.est === "in"; placares[j.id] = agora;
    const mostra = j.est !== "pre" && !(j.est === "parado" && !j.casa.pts && !j.fora.pts), ab = abertos.has(j.id);
    const time = (t, o) => `<span class="jtime${j.est === "post" && t.pts < o.pts ? " mut" : ""}">${t.logo ? `<img src="${esc(t.logo)}" alt="" width="22" height="22" loading="lazy" referrerpolicy="no-referrer">` : '<i class="jsem"></i>'}<span>${esc(t.nome)}</span><b>${mostra ? t.pts : ""}</b></span>`;
    const bets = j.bets.map(p => { const s = situacao(p, j);
      return `<li class="${s.c}"><span><b>${esc(p.selecao === "Draw" ? "Empate" : p.selecao)}</b> <small>${esc(mercNome(p.mercado, espDe(p)))} · @ ${p.odd.toFixed(2)}${p.tipo ? " · ao vivo" : ""}${p.extra ? " · extra" : ""}</small></span><span class="jsit">${s.pago || s.c === "" ? "" : s.c === "ok" ? "▲ " : "▼ "}${esc(s.t)}</span></li>`; }).join("");
    return `<article class="jogo ${j.est === "in" ? "vivo" : ""}${j.bets.length ? " meu" : ""}${mudou ? " mudou" : ""}"><button class="jtopo" id="j-${esc(j.id)}" data-id="${esc(j.id)}" aria-expanded="${ab}">
      <span class="jhora">${j.est === "in" ? `<b class="pulso">${esc(j.txt)}</b>` : j.est === "pre" ? hm(j.ini) : `${esc(j.txt)} <span class="mut">${hm(j.ini)}</span>`}<span class="jseta">${ab ? "▴" : "▾"}</span></span>${time(j.casa, j.fora)}${time(j.fora, j.casa)}</button>
      ${bets ? `<ul class="jbets">${bets}</ul>` : ""}${ab ? `<div class="jdet">${detalhe(j)}</div>` : ""}</article>`;
  }
  function desenhar() {
    const js = montar(), vivo = js.filter(j => j.est === "in"), com = js.filter(j => j.bets.length), foco = document.activeElement && document.activeElement.id;
    const emJogo = vivo.flatMap(j => j.bets.filter(p => p.resultado === "pendente").map(p => situacao(p, j))), verdes = emJogo.filter(s => s.c === "ok").length;
    $("#jTiles").innerHTML = [["Jogos", js.length], ["Ao vivo agora", vivo.length], ["Jogos com aposta", com.length], ["Apostas em jogo no verde", emJogo.length ? `${verdes} de ${emJogo.length}` : "—"]]
      .map(([l, v]) => `<div class="tile"><span class="mut">${l}</span><b>${v}</b></div>`).join("");
    document.querySelectorAll("#vJogos [data-dia]").forEach(b => b.setAttribute("aria-pressed", +b.dataset.dia === dia));
    document.querySelectorAll("#vJogos [data-f]").forEach(b => b.setAttribute("aria-pressed", b.dataset.f === filtro));
    document.querySelectorAll("#vJogos [data-e]").forEach(b => b.setAttribute("aria-pressed", b.dataset.e === esp));
    const ve = js.filter(j => (!esp || (esp === "Basquete" ? j.bas : !j.bas && j.esporte !== "Tênis")) && (filtro === "todos" || (filtro === "vivo" ? j.est === "in" : filtro === "meus" ? j.bets.length : j.est === "post")));
    const grupos = {}; ve.forEach(j => (grupos[j.sk || j.liga] ||= []).push(j));
    const peso = l => (l.some(j => j.est === "in" && j.bets.length) ? 0 : l.some(j => j.bets.length) ? 1 : l.some(j => j.est === "in") ? 2 : 3), ord = {in: 0, sem: 1, pre: 1, parado: 2, post: 3}, chaves = Object.keys(LIGAS);
    const html = Object.values(grupos).sort((a, b) => peso(a) - peso(b) || chaves.indexOf(a[0].sk) - chaves.indexOf(b[0].sk)).map(l => `<section><h2>${ligaTd({sport_key: l[0].sk, liga: l[0].liga})} <span class="mut">${l.length}</span></h2><div class="jgrid">${
      l.sort((a, b) => ord[a.est] - ord[b.est] || !!b.bets.length - !!a.bets.length || a.ini - b.ini).map(cartao).join("")}</div></section>`).join("");
    $("#jLista").innerHTML = html || `<p class="mut">${filtro === "vivo" ? "Nenhum jogo ao vivo agora." : filtro === "meus" ? "Nenhum jogo com aposta neste dia." : filtro === "fim" ? "Nenhum jogo encerrado ainda." : "Nenhum jogo das ligas acompanhadas neste dia."}</p>`;
    $("#jAviso").textContent = falhas ? `${falhas} liga(s) não responderam agora; tento de novo sozinho.` : "";
    if (foco && foco.startsWith("j-")) { const b = document.getElementById(foco); if (b) b.focus({preventScroll: true}); }
  }
  async function planilhas() {
    apostas = (await Promise.all(ARQS.map(a => lerArq(a).then(r => { if (r.status === 401) location.reload(); return r.ok ? r.json() : []; }).catch(() => [])))).flat().filter(p => p.casa_time && p.inicio);
  }
  async function atualizar(tudo) {
    if (ocupado && !tudo) return; ocupado = true; $("#status").textContent = "carregando...";
    if (diaLido !== alvo()) $("#jLista").innerHTML = '<p class="mut">Buscando os placares...</p>';
    try {
      const [ok] = await Promise.all([ler(tudo), tudo ? planilhas() : null]);
      if (ok) { desenhar(); $("#status").textContent = "placar das " + new Date().toLocaleTimeString("pt-BR"); }
    } catch (e) { $("#status").textContent = "erro ao carregar"; } finally { ocupado = false; }
  }
  const visivel = () => esporte === "Jogos" && !document.hidden;
  function abrir() {
    atualizar(true);
    if (!timer) timer = setInterval(() => { if (visivel()) atualizar(Date.now() - cheia > 6e5 || diaLido !== alvo()); }, 30000);  // só ligas com jogo rolando
  }
  $("#vJogos").addEventListener("click", ev => {
    const b = ev.target.closest("button"); if (!b) return;
    if (b.dataset.id) { abertos.has(b.dataset.id) ? abertos.delete(b.dataset.id) : abertos.add(b.dataset.id); desenhar(); }
    else if (b.dataset.dia) { dia = +b.dataset.dia; placares = {}; atualizar(true); document.querySelectorAll("#vJogos [data-dia]").forEach(x => x.setAttribute("aria-pressed", x === b)); }
    else { if (b.dataset.f) filtro = b.dataset.f; else esp = b.dataset.e; desenhar(); }
  });
  return {abrir, achar, avaliar, daEspn, daEuro, LIGAS};
})();
