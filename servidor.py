"""Servidor local do site. Rode: python servidor.py  e abra http://localhost:8765"""
import json
import sys
import threading
import time
from datetime import datetime
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import bot

PORTA = 8765
WEB = bot.RAIZ / "web"
HIST = bot.RAIZ / "dados" / "historico.json"
EDITAVEIS = {"ev_minimo", "odd_minima", "odd_maxima", "min_casas", "banca", "fracao_kelly",
             "aposta_maxima_pct", "casa_referencia", "regioes", "mercados", "minhas_casas",
             "esportes_fixos", "esportes_reserva", "incluir_tenis_ativo", "max_esportes_por_busca", "api_key",
             "whatsapp_numero", "whatsapp_apikey", "telegram_token", "telegram_chat_id", "alerta_ev_minimo", "max_alertas", "busca_automatica_horas"}
SEGREDOS = ("api_key", "whatsapp_apikey", "telegram_token")


def ler_hist():
    return json.loads(HIST.read_text(encoding="utf-8")) if HIST.exists() else []


def salvar_hist(h):
    HIST.parent.mkdir(exist_ok=True)
    HIST.write_text(json.dumps(h, ensure_ascii=False, indent=1), encoding="utf-8")


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, status=200):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _corpo(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            b = (WEB / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(b)
        elif self.path == "/api/apostas":
            self._json(json.loads(bot.CACHE.read_text(encoding="utf-8")) if bot.CACHE.exists() else None)
        elif self.path == "/api/config":
            cfg = bot.carregar_config()
            cfg["tem_chave"] = bool(cfg.get("api_key"))
            cfg["tem_whatsapp"] = bool(cfg.get("whatsapp_apikey"))
            cfg["tem_telegram"] = bool(cfg.get("telegram_token"))
            for k in SEGREDOS:
                cfg[k] = ""
            self._json(cfg)
        elif self.path == "/api/historico":
            self._json(ler_hist())
        elif self.path == "/prompt-analista.md":
            b = (WEB / "prompt-analista.md").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b)
        elif self.path == "/api/planilha":
            self._json(bot.ler_planilha())
        elif self.path == "/planilha.csv":
            b = bot.PLANILHA_CSV.read_bytes() if bot.PLANILHA_CSV.exists() else b""
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", "attachment; filename=planilha-radar-do-rafa.csv")
            self.end_headers()
            self.wfile.write(b)
        else:
            self._json({"erro": "não encontrado"}, 404)

    def do_POST(self):
        try:
            if self.path.startswith("/api/buscar"):
                cfg = bot.carregar_config()
                if "demo=1" in self.path:
                    self._json(bot.demo(cfg))
                else:
                    res = bot.buscar(cfg)
                    atualizar_planilha(cfg, res)
                    try:
                        res["alertas_enviados"] = bot.alertar(cfg, res)
                    except Exception as e:
                        res["erros"].append(f"Alertas: {e}")
                    self._json(res)
            elif self.path == "/api/testar-whatsapp":
                cfg = bot.carregar_config()
                if not bot.canais(cfg):
                    raise RuntimeError("Configure o Telegram (token e chat id) ou o WhatsApp.")
                bot.enviar(cfg, [("Teste do bot de value bets: alertas funcionando ✅", True)])
                self._json({"ok": True})
            elif self.path == "/api/config":
                novo = {k: v for k, v in self._corpo().items() if k in EDITAVEIS}
                for k in SEGREDOS:
                    if not novo.get(k):
                        novo.pop(k, None)  # campo vazio = manter a chave atual
                cfg = bot.carregar_config()
                cfg.update(novo)
                bot.CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
                self._json({"ok": True})
            elif self.path == "/api/historico":
                d = self._corpo()
                h = ler_hist()
                if d.get("acao") == "adicionar":
                    a = d["aposta"]
                    a.update(id=uuid.uuid4().hex[:8], resultado="pendente")
                    h.append(a)
                elif d.get("acao") == "resultado":
                    for a in h:
                        if a["id"] == d["id"]:
                            a["resultado"] = d["resultado"]
                elif d.get("acao") == "remover":
                    h = [a for a in h if a["id"] != d["id"]]
                salvar_hist(h)
                self._json(h)
            else:
                self._json({"erro": "não encontrado"}, 404)
        except Exception as e:
            self._json({"erro": str(e)}, 400)


def atualizar_planilha(cfg, res):
    try:
        res["planilha_novas"] = bot.registrar_planilha(res)
        res["planilha_resultados"] = bot.liquidar(cfg)
    except Exception as e:
        res["erros"].append(f"Planilha: {e}")


def busca_automatica():
    """Busca sozinho a cada N horas (config busca_automatica_horas; 0 desliga) e alerta no WhatsApp."""
    while True:
        try:
            cfg = bot.carregar_config()
            horas = float(cfg.get("busca_automatica_horas") or 0)
            ultima = None
            if bot.CACHE.exists():
                c = json.loads(bot.CACHE.read_text(encoding="utf-8"))
                ultima = None if c.get("demo") else datetime.fromisoformat(c["atualizado"]).timestamp()
            if horas > 0 and cfg.get("api_key") and (ultima is None or time.time() - ultima >= horas * 3600):
                res = bot.buscar(cfg)
                atualizar_planilha(cfg, res)
                n = bot.alertar(cfg, res)
                print(f"[{datetime.now():%d/%m %H:%M}] busca automática: {len(res['apostas'])} value bets, {n} alerta(s) no WhatsApp")
        except Exception as e:
            print(f"[{datetime.now():%d/%m %H:%M}] erro na busca automática: {e}")
        time.sleep(300)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    url = f"http://localhost:{PORTA}"
    print(f"Site rodando em {url}  (Ctrl+C para parar)")
    if "--sem-navegador" not in sys.argv:
        webbrowser.open(url)
    threading.Thread(target=busca_automatica, daemon=True).start()
    ThreadingHTTPServer(("127.0.0.1", PORTA), H).serve_forever()
