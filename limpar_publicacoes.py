"""Apaga as publicações antigas do site na Cloudflare e deixa só a mais nova. Cada publicação tem um endereço próprio
(xxxx.radardorafa.pages.dev) com os dados e os usuários do dia: as de antes do login são abertas, e nas outras um acesso já
removido ainda entraria. Nada se perde: o site é refeito a partir do repositório."""
import json
import os
import urllib.request

API = "https://api.cloudflare.com/client/v4/accounts/{}/pages/projects/radardorafa/deployments".format(os.environ.get("CLOUDFLARE_ACCOUNT_ID", ""))


def api(caminho="", metodo="GET"):
    r = urllib.request.Request(API + caminho, method=metodo, headers={"Authorization": "Bearer " + os.environ["CLOUDFLARE_API_TOKEN"]})
    with urllib.request.urlopen(r, timeout=20) as x:
        return json.load(x)


if __name__ == "__main__":
    lista = sorted(api("?per_page=25")["result"], key=lambda d: d["created_on"], reverse=True)
    n = 0
    for d in lista[1:]:
        try:
            api(f"/{d['id']}?force=true", "DELETE")
            n += 1
        except Exception as e:
            print(f"não apagou uma publicação: {type(e).__name__} {getattr(e, 'code', '')}")
    print(f"publicações antigas apagadas: {n} de {len(lista) - 1}")
