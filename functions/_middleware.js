// Login do Radar do Rafa. Roda na Cloudflare antes de QUALQUER arquivo do site (página, planilhas, imagens): sem sessão válida, nada sai.
// Os usuários vêm do segredo USUARIOS_SITE do GitHub (gravado por usuarios_site.py; o bot.yml cria site_usuarios.js na publicação).
// A senha nunca chega aqui: o navegador manda uma chave derivada (PBKDF2, 210 mil voltas) e só o SHA-256 dela fica guardado.
import DADOS from "../site_usuarios.js";

const MIN30 = 30 * 60 * 1000, DIAS30 = 30 * 24 * 3600 * 1000;
const te = new TextEncoder();
const hex = b => [...new Uint8Array(b)].map(x => x.toString(16).padStart(2, "0")).join("");
const sha = async s => hex(await crypto.subtle.digest("SHA-256", te.encode(s)));
async function hmac(msg) {
  const k = await crypto.subtle.importKey("raw", te.encode(DADOS.segredo), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return hex(await crypto.subtle.sign("HMAC", k, te.encode(msg)));
}
function igual(a, b) {  // tempo constante
  a = String(a); b = String(b);
  let d = a.length ^ b.length;
  for (let i = 0; i < b.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}
const usuario = login => Object.prototype.hasOwnProperty.call(DADOS.usuarios || {}, login) ? DADOS.usuarios[login] : null;
const vencido = u => !!u.exp && Date.now() > u.exp;

async function cookies(login, u, longa) {
  const fim = Date.now() + (longa ? DIAS30 : MIN30);
  const corpo = [encodeURIComponent(login), fim, longa ? 1 : 0, u.v].join("|");
  const idade = longa ? `; Max-Age=${DIAS30 / 1000}` : "";
  return [`radar=${corpo}|${await hmac(corpo)}; Path=/; HttpOnly; Secure; SameSite=Lax${idade}`,
          `radar_curta=${longa ? 0 : 1}; Path=/; Secure; SameSite=Lax${idade}`];  // só diz à página se vale a saída por inatividade
}
async function sessao(request) {
  const c = (request.headers.get("Cookie") || "").split(/;\s*/).find(x => x.startsWith("radar="));
  if (!c) return null;
  const p = c.slice(6).split("|");
  if (p.length !== 5 || !igual(p[4], await hmac(p.slice(0, 4).join("|"))) || Date.now() > +p[1]) return null;
  const login = decodeURIComponent(p[0]), u = usuario(login);
  return u && !vencido(u) && igual(p[3], u.v) ? { login, u, longa: p[2] === "1" } : null;  // senha trocada ou acesso removido derruba a sessão
}
const BASE = { "Cache-Control": "private, no-store", "X-Robots-Tag": "noindex, nofollow", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer" };
const json = (d, status) => new Response(JSON.stringify(d), { status, headers: { ...BASE, "Content-Type": "application/json" } });

// E-mail ao admin (Resend) só no PRIMEIRO acesso de cada usuário, em qualquer aparelho. Quem já entrou fica marcado no KV "AVISOS".
// Sem o KV não envia, para nunca repetir; se o envio falhar, tenta de novo no próximo login. O dono não gera aviso.
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
async function primeiroAcesso(login, u, env) {
  try {
    const a = DADOS.aviso || {}, marca = "pa:" + login;
    if (login === "dono" || !a.chave || !a.email || !env.AVISOS || await env.AVISOS.get(marca)) return;
    const quando = new Date().toLocaleString("pt-BR", { timeZone: "America/Sao_Paulo" });
    const r = await fetch(a.url || "https://api.resend.com/emails", {
      method: "POST",
      headers: { Authorization: "Bearer " + a.chave, "Content-Type": "application/json" },
      body: JSON.stringify({
        from: "Radar do Rafa <onboarding@resend.dev>", to: [a.email], subject: `Radar do Rafa · Primeiro acesso: ${u.nome || login}`,
        html: `<div style="font-family:Segoe UI,Arial,sans-serif;font-size:15px;color:#18233a"><p><b>${esc(u.nome || login)}</b> (${esc(login)}) entrou no Radar do Rafa pela primeira vez.</p>`
          + (u.exp ? `<p>Acesso válido até ${new Date(u.exp).toLocaleDateString("pt-BR", { timeZone: "America/Sao_Paulo" })}.</p>` : "")
          + `<p style="color:#5f6b7f;font-size:13px">${esc(quando)} (Brasília)</p></div>`,
      }),
    });
    if (r.ok) await env.AVISOS.put(marca, new Date().toISOString());
    else console.log("aviso de primeiro acesso: HTTP " + r.status);
  } catch (e) { console.log("aviso de primeiro acesso: " + e.name); }
}

async function entrar(request, env, waitUntil) {
  let d;
  try { d = await request.json(); } catch (e) { return json({ erro: "pedido" }, 400); }
  const login = String(d.u || "").trim().toLowerCase(), u = usuario(login);
  const certo = igual(await sha(String(d.k || "")), u ? u.h : "0".repeat(64));
  if (!u || !certo) {
    await new Promise(r => setTimeout(r, 1000));  // atrasa quem fica tentando senhas
    return json({ erro: "senha" }, 401);
  }
  if (vencido(u)) return json({ erro: "vencido", em: u.exp }, 403);
  waitUntil(primeiroAcesso(login, u, env));  // não atrasa nem impede a entrada
  const r = json({ ok: true }, 200);
  for (const c of await cookies(login, u, !!d.lem)) r.headers.append("Set-Cookie", c);
  return r;
}

// As planilhas mudam dezenas de vezes por dia, e o plano grátis fala em 500 publicações por mês. Por isso elas vêm do repositório na
// hora do acesso (cópia de até 1 min na Cloudflare); se o GitHub falhar, vale a cópia que foi junto na última publicação.
const PLANILHAS = ["planilha", "planilha_aovivo", "planilha_tenis", "planilha_tenis_aovivo"].map(n => `/${n}.json`);
async function planilha(rota) {
  try {
    const r = await fetch("https://raw.githubusercontent.com/rafaelgomesx3-cloud/radardorafa/main/dados" + rota,
      { cf: { cacheTtlByStatus: { "200-299": 60, "400-599": 0 }, cacheEverything: true }, signal: AbortSignal.timeout(5000) });
    const t = r.ok ? (await r.text()).trim() : "";
    return t.startsWith("[") && t.endsWith("]") ? t : null;
  } catch (e) { return null; }
}

// Aba Placares (usuário, 29/12/2026): placar da NBA pela balldontlie. A chave nunca sai daqui. O robô usa a mesma chave (60 por minuto no total), por isso a
// leitura é repartida entre quem está com a aba aberta: no máximo 1 a cada 6 s com jogo rolando, 30 s depois de uma falha, 1 min sem jogo.
const NBA = { d: null }, COFRE = "https://radardorafa.pages.dev/_interno/placar-nba";
const acabou = j => /final|post/i.test(`${j.status_state || ""} ${j.status || ""}`);
const rolando = j => j.period >= 1 && !acabou(j);
function enxuto(j) {
  const lado = l => ({ nome: j[l + "_team"]?.full_name || "", sigla: j[l + "_team"]?.abbreviation || "", pts: j[l + "_team_score"] ?? null,
    q: ["q1", "q2", "q3", "q4", "ot1", "ot2", "ot3"].map(k => j[`${l}_${k}`] ?? null) });
  return { id: j.id, inicio: j.datetime || null, fase: /postpon|cancel/i.test(`${j.status_state || ""} ${j.status || ""}`) ? "adiado" : acabou(j) ? "fim" : rolando(j) ? "vivo" : "antes",
    periodo: j.period || 0, relogio: String(j.time || ""), status: String(j.status || ""), casa: lado("home"), fora: lado("visitor") };
}
async function placarNba(waitUntil) {
  if (!DADOS.nba) return null;
  const agora = Date.now(), dia = new Date(agora - 8 * 3600 * 1000).toISOString().slice(0, 10), cofre = globalThis.caches?.default;  // o dia vira às 5h de Brasília
  let d = NBA.d;
  try {
    const c = cofre && await cofre.match(COFRE), x = c && await c.json();
    if (x && (!d || x.tentou > d.tentou)) d = x;
  } catch (e) {}
  if (d && d.dia !== dia) d = null;
  if (d && agora - d.tentou < d.espera) return d;
  try {
    const r = await fetch(`https://api.balldontlie.io/v1/games?dates[]=${dia}&per_page=100`, { headers: { Authorization: DADOS.nba, Accept: "application/json" }, signal: AbortSignal.timeout(6000) });
    if (!r.ok) throw new Error("HTTP " + r.status);
    const jogos = (await r.json()).data.map(enxuto);
    const perto = jogos.some(j => j.fase === "antes" && new Date(j.inicio) - agora < 5 * 60 * 1000);
    d = { dia, lida: agora, tentou: agora, espera: jogos.some(j => j.fase === "vivo") ? 6000 : perto ? 15000 : 60000, jogos };
  } catch (e) {
    console.log("placar da NBA: " + (/^HTTP \d+$/.test(e.message) ? e.message : e.name));
    d = { dia, lida: d?.lida ?? null, tentou: agora, espera: 30000, jogos: d?.jogos ?? null };  // segue com a última leitura; a página diz a idade
  }
  NBA.d = d;
  if (cofre) waitUntil(cofre.put(COFRE, new Response(JSON.stringify(d), { headers: { "Cache-Control": "public, max-age=3600" } })).catch(() => {}));
  return d;
}

export async function onRequest({ request, next, env, waitUntil }) {
  const rota = new URL(request.url).pathname;
  if (!DADOS.segredo) return new Response("Site em manutenção.", { status: 503, headers: BASE });  // sem cadastro, fecha: nunca abre
  if (rota === "/entrar" && request.method === "POST") return entrar(request, env, waitUntil);
  if (rota === "/sair") {
    const r = new Response(null, { status: 303, headers: { ...BASE, Location: "/" } });
    for (const n of ["radar", "radar_curta"]) r.headers.append("Set-Cookie", `${n}=; Path=/; Max-Age=0; Secure; SameSite=Lax`);
    return r;
  }
  const robo = request.headers.get("X-Robo"), s = robo ? null : await sessao(request);
  if (s || (robo && igual(robo, await hmac("robo")))) {
    if (rota === "/placar.json") {
      const p = await placarNba(waitUntil), r = p?.jogos ? json({ ha: Math.round((Date.now() - p.lida) / 1000), jogos: p.jogos }, 200) : json({ erro: "placar" }, 503);
      if (s && !s.longa) for (const c of await cookies(s.login, s.u, false)) r.headers.append("Set-Cookie", c);
      return r;
    }
    const d = PLANILHAS.includes(rota) ? await planilha(rota) : null;
    const a = d ? new Response(d, { headers: { "Content-Type": "application/json" } }) : await next(), r = new Response(a.body, a);
    if (PLANILHAS.includes(rota)) r.headers.set("X-Dados", d ? "github" : "copia");
    r.headers.set("Cache-Control", "private, no-cache");
    r.headers.set("X-Robots-Tag", BASE["X-Robots-Tag"]);
    if (s && !s.longa) for (const c of await cookies(s.login, s.u, false)) r.headers.append("Set-Cookie", c);  // renova os 30 min
    return r;
  }
  if (!(request.headers.get("Accept") || "").includes("text/html")) return json({ erro: "login" }, 401);
  return new Response(TELA, { status: 401, headers: { ...BASE, "Content-Type": "text/html; charset=utf-8" } });
}

const TELA = `<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow"><title>Radar do Rafa - Entrar</title><meta name="theme-color" content="#0f1216">
<style>
*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:radial-gradient(ellipse at top,#17335f 0%,#0f1216 70%);color:#fff;padding:16px}
.card{width:100%;max-width:400px;text-align:center}
h1{font-size:1.7rem;margin:0 0 18px}
form{text-align:left;background:rgba(255,255,255,.05);border:1px solid rgba(76,141,255,.45);border-radius:14px;padding:20px 22px 18px}
label{display:block;font-size:.85rem;font-weight:600;color:#9cc1ff;margin:12px 0 4px}label:first-child{margin-top:0}
input[type=text],input[type=password]{width:100%;padding:11px 12px;border:1px solid transparent;border-radius:8px;font-size:1rem;background:#fff;color:#1a1a1a}
input:focus{outline:2px solid #4c8dff;outline-offset:1px}
.lembrar{display:flex;align-items:center;gap:8px;margin:14px 0 2px;font-size:.88rem;color:rgba(255,255,255,.9);font-weight:400}
.nota{margin:2px 0 0;font-size:.78rem;color:rgba(255,255,255,.65)}
button{width:100%;margin-top:16px;padding:12px;border:0;border-radius:8px;background:#1f6feb;color:#fff;font-size:1rem;font-weight:700;cursor:pointer}
button:hover{filter:brightness(1.1)}button:disabled{opacity:.6;cursor:wait}
.senha{position:relative}.senha input{padding-right:84px}
.olho{position:absolute;right:4px;top:4px;bottom:4px;width:auto;margin:0;padding:0 10px;background:none;color:#1f4f9e;font-size:.8rem}
.erro{color:#ffb4a8;font-size:.88rem;min-height:1.2em;margin-top:10px;text-align:center}
.rodape{margin:18px 0 0;font-size:.75rem;color:rgba(255,255,255,.6)}
</style></head><body><main class="card">
<h1>📡 Radar do Rafa</h1>
<form id="f" autocomplete="on">
<label for="u">Usuário</label><input type="text" id="u" name="username" autocomplete="username" autocapitalize="none" spellcheck="false" required>
<label for="p">Senha</label><div class="senha"><input type="password" id="p" name="password" autocomplete="current-password" required><button type="button" id="olho" class="olho" aria-pressed="false">Mostrar</button></div>
<label class="lembrar"><input type="checkbox" id="lem" checked> Manter conectado neste aparelho</label>
<p class="nota">Desmarcado, a sessão termina após 30 minutos sem uso.</p>
<button id="b" type="submit">Entrar</button><div class="erro" id="e" role="alert"></div></form>
<p class="rodape">Página sem fins lucrativos</p></main>
<script>
(()=>{const q=i=>document.getElementById(i),te=new TextEncoder(),b=q("b"),e=q("e"),p=q("p");
q("olho").onclick=()=>{const v=p.type==="password";p.type=v?"text":"password";q("olho").textContent=v?"Esconder":"Mostrar";q("olho").setAttribute("aria-pressed",v)};
try{if(sessionStorage.getItem("radar.inativo")){sessionStorage.removeItem("radar.inativo");e.textContent="Você saiu após 30 minutos sem uso. Entre de novo."}}catch(x){}
q("f").onsubmit=async ev=>{ev.preventDefault();e.textContent="";b.disabled=true;b.textContent="Verificando…";
try{const u=q("u").value.trim().toLowerCase(),k=await crypto.subtle.importKey("raw",te.encode(p.value.trim()),"PBKDF2",false,["deriveBits"]);
const d=await crypto.subtle.deriveBits({name:"PBKDF2",hash:"SHA-256",salt:te.encode("radardorafa:"+u),iterations:210000},k,256);
const h=[...new Uint8Array(d)].map(x=>x.toString(16).padStart(2,"0")).join("");
const r=await fetch("/entrar",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({u,k:h,lem:q("lem").checked})});
if(r.ok){location.reload();return}
const j=await r.json().catch(()=>({}));
e.textContent=j.erro==="vencido"?"Seu acesso venceu em "+new Date(j.em).toLocaleDateString("pt-BR")+". Entre em contato com o Admin.":j.erro==="senha"?"Usuário ou senha incorretos.":"Não consegui entrar agora. Tente de novo."}
catch(x){e.textContent="Não consegui entrar agora. Confira a internet e tente de novo."}
b.disabled=false;b.textContent="Entrar"}})();
</script></body></html>`;
