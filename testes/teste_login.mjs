// Login do site: sem sessão válida nada sai. Roda com: node testes/teste_login.mjs (usuário e segredo inventados, sem internet).
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { copyFileSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const raiz = fileURLToPath(new URL("..", import.meta.url)), pasta = mkdtempSync(join(tmpdir(), "radar-"));
const sha = s => createHash("sha256").update(s).digest("hex");
async function carregar(nome, dados) {
  const p = join(pasta, nome);
  mkdirSync(join(p, "functions"), { recursive: true });
  writeFileSync(join(p, "package.json"), '{"type":"module"}');
  writeFileSync(join(p, "site_usuarios.js"), "export default " + JSON.stringify(dados));
  copyFileSync(join(raiz, "functions/_middleware.js"), join(p, "functions/_middleware.js"));
  return (await import(pathToFileURL(join(p, "functions/_middleware.js")))).onRequest;
}
globalThis.fetch = async () => { throw new Error("teste sem internet"); };
let saiu = 0;
const pedir = (f, rota, op = {}) => f({ request: new Request("https://site.teste" + rota, op), env: {}, waitUntil() {}, next: async () => { saiu++; return new Response("CONTEUDO"); } });
const entrar = (f, u, k) => pedir(f, "/entrar", { method: "POST", body: JSON.stringify({ u, k, lem: true }) });
const cookie = r => r.headers.getSetCookie().find(c => c.startsWith("radar=")).split(";")[0];
try {
  const usuarios = { ana: { h: sha("chave-ana"), v: "1", nome: "Ana" }, velho: { h: sha("chave-velho"), v: "1", exp: Date.now() - 1000 } };
  const f = await carregar("a", { segredo: "segredo-de-teste", usuarios });
  for (const rota of ["/", "/index.html", "/planilha.json", "/planilha_aovivo.json", "/bandeiras/br.svg"]) assert.equal((await pedir(f, rota)).status, 401, rota);
  assert.equal((await entrar(f, "ana", "errada")).status, 401);
  assert.equal((await entrar(f, "ninguem", "chave-ana")).status, 401);
  assert.equal((await entrar(f, "velho", "chave-velho")).status, 403);
  const r = await entrar(f, " ANA ", "chave-ana"), c = cookie(r);
  assert.equal(r.status, 200);
  assert.match(r.headers.getSetCookie()[0], /HttpOnly; Secure; SameSite=Lax/);
  assert.equal(saiu, 0, "nada pode sair antes do login");
  const ok = await pedir(f, "/planilha.json", { headers: { Cookie: c } });
  assert.deepEqual([ok.status, await ok.text(), ok.headers.get("X-Dados")], [200, "CONTEUDO", "copia"]);  // GitHub fora do ar: vale a cópia
  saiu = 0;
  const p = c.slice(6).split("|");
  for (const [nome, falso] of Object.entries({ outro_usuario: ["velho", ...p.slice(1)], prazo_maior: [p[0], +p[1] + 1e9, ...p.slice(2)], assinatura: [...p.slice(0, 4), "0".repeat(64)], curto: ["ana"] }))
    assert.equal((await pedir(f, "/", { headers: { Cookie: "radar=" + falso.join("|") } })).status, 401, nome);
  assert.equal((await pedir(f, "/", { headers: { "X-Robo": "chute" } })).status, 401);
  const trocada = await carregar("b", { segredo: "segredo-de-teste", usuarios: { ana: { ...usuarios.ana, v: "2" } } });
  assert.equal((await pedir(trocada, "/", { headers: { Cookie: c } })).status, 401, "senha trocada derruba a sessão");
  assert.equal((await pedir(await carregar("c", {}), "/")).status, 503, "sem cadastro o site fecha");
  assert.equal(saiu, 0, "conteúdo saiu sem sessão válida");
  // aba Placares: só com login, sem a chave na resposta, e a segunda página aberta não gasta outra consulta
  const semRede = globalThis.fetch;
  let lidas = 0;
  globalThis.fetch = async (u, o) => { lidas++; assert.equal(o.headers.Authorization, "CHAVE-NBA");
    return new Response(JSON.stringify({ data: [{ id: 1, datetime: "2026-12-30T00:00:00.000Z", status: "3rd Qtr", status_state: "in_progress", period: 3, time: "Q3 5:21", home_team: { full_name: "Atlanta Hawks", abbreviation: "ATL" },
      visitor_team: { full_name: "Chicago Bulls", abbreviation: "CHI" }, home_team_score: 80, visitor_team_score: 77, home_q1: 30, visitor_q1: 25 }] })); };
  const n = await carregar("d", { segredo: "segredo-de-teste", usuarios, nba: "CHAVE-NBA" });
  assert.equal((await pedir(n, "/placar.json")).status, 401);
  assert.equal(lidas, 0, "sem login não consulta");
  const pl = await pedir(n, "/placar.json", { headers: { Cookie: c } }), txt = await pl.text(), j = JSON.parse(txt).jogos[0];
  assert.deepEqual([pl.status, txt.includes("CHAVE"), j.fase, j.casa.sigla, j.casa.pts, j.fora.q[0]], [200, false, "vivo", "ATL", 80, 25]);
  await pedir(n, "/placar.json", { headers: { Cookie: c } });
  assert.equal(lidas, 1);
  globalThis.fetch = semRede;
  assert.equal((await pedir(f, "/placar.json", { headers: { Cookie: c } })).status, 503, "sem chave, só a aba fica sem dado");
  console.log("TUDO OK");
} finally { rmSync(pasta, { recursive: true, force: true }); }
