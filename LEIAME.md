# Value Bets (uso pessoal)

Bot que busca odds na The Odds API e mostra apostas com valor esperado positivo (value bets).

## Como usar
1. Dê dois cliques em `iniciar.bat` (ou rode `python servidor.py`). O site abre em http://localhost:8765
2. Crie uma chave grátis em https://the-odds-api.com e cole na aba **Critérios**.
3. Clique em **Buscar odds agora**.

## Alertas no Telegram (em uso)
- Bot: @radar_valor_rafael_bot. Segredos no GitHub: `TELEGRAM_TOKEN` e `TELEGRAM_CHAT_ID`.
- Recebe até 5 apostas novas por dia (EV acima de 4%), uma por seleção com a melhor odd.

## Push no celular (app ntfy)
- Instale o app **ntfy** (Android/iPhone) e assine o tópico secreto. Segredo no GitHub: `NTFY_TOPICO` (cópia local em `dados/ntfy_topico.txt`, fora do Git).
- Só o AO VIVO gera push: alerta da aposta, green/red quando o jogo termina e contagem de greens e reds às 14:00 e às 23:00. O pré-jogo entra no green/red e na contagem; o alerta da aposta e o relatório ficam no Telegram. Quem souber o tópico lê os avisos: não divulgue.

## Alertas no WhatsApp (opcional, via CallMeBot)
1. Abra o guia oficial: https://www.callmebot.com/blog/free-api-whatsapp-messages/ e salve o número do bot que aparece lá nos contatos do celular.
2. Mande para esse número, pelo WhatsApp, a frase de ativação indicada no guia. O bot responde com a sua apikey (se não chegar em 2 min, tente de novo após 24h).
3. Na aba **Critérios**, preencha seu número (ex.: +5596991234567) e a apikey, salve e clique em **Testar WhatsApp**.
4. Deixe o `iniciar.bat` rodando: o bot busca sozinho a cada `busca_automatica_horas` (padrão 24h) e manda as apostas novas com EV acima do limite de alerta (padrão 4%). Cada aposta é avisada uma vez só.

## Planilha automática (aba no site)
- Toda value bet nova é anotada sozinha (uma por jogo + mercado + seleção, com a melhor odd). Dados de demonstração não entram.
- Depois do jogo, o bot busca o placar (endpoint /scores, 2 consultas por liga com jogos pendentes) e preenche ganhou/perdeu/anulada e o lucro.
- Mostra acertos, lucro, ROI e lucro em unidades. Arquivos: `dados/planilha.json` e `dados/planilha.csv` (abre no Excel/Google Planilhas; também tem botão de download na aba).
- Placares só ficam disponíveis por 3 dias; depois disso a aposta vira "sem placar".

## Site público (Cloudflare Pages: https://radardorafa.pages.dev/)
- O GitHub Actions (`.github/workflows/bot.yml`) roda o bot todo dia às 06:00 e às 12:00 (Brasília), manda os alertas no WhatsApp e publica o site, sem o PC ligado. Para rodar na hora: aba **Actions** > **Bot de value bets** > **Run workflow**.
- As chaves ficam em **Settings > Secrets and variables > Actions**: `ODDS_API_KEY`, `WHATSAPP_NUMERO`, `WHATSAPP_APIKEY`. Sem a chave de odds, o site mostra dados de demonstração.
- No site público, os critérios são só leitura (para mudar, edite `config.json` no GitHub) e o histórico fica salvo no navegador de cada aparelho.
- A cota grátis (500/mês) é dividida entre o GitHub e o uso local.

## Como o bot decide
- Probabilidade justa = odds da Pinnacle sem a margem (ou o consenso das casas quando a Pinnacle não cobre o jogo).
- EV = prob. justa × odd − 1. Aparece só o que passa nos critérios (EV mínimo, faixa de odds, mínimo de casas).
- Odd de 2,30 (`odd_teto`) para cima só entra com contexto a favor (`odd_alta.py`); sem contexto fica anotada em silêncio, com resultado, para medir.
- Stake = Kelly fracionado (padrão 1/4) da banca, limitada a 3% por aposta.

## Arquivos
- `config.json`: critérios e chave (também editáveis pelo site)
- `bot.py`: busca e análise (`python bot.py --demo` testa sem gastar cota)
- `servidor.py` + `web/index.html`: o site
- `dados/`: última busca e histórico das suas apostas

Cota grátis: 500 requisições/mês. Cada liga por busca = 1 requisição × regiões × mercados (padrão: cerca de 15 por busca).

- `agenda.py`: sem jogo perto, o monitor ao vivo lê a lista da Unibet a cada 30 min (5 min se a agenda estiver incompleta); 10 min antes do jogo volta ao ritmo normal. `config.json`: `agenda` (false desliga).

## Backtest (temporadas passadas)
- `backtest/backtest.py` testa a regra do bot em ~21 mil jogos de 10 ligas europeias (2019/20 a 2024/25), com dados grátis do football-data.co.uk via biblioteca `sports-betting`.
- Rodar: `.venv-sb\Scripts\python.exe backtest\backtest.py` (o `.venv-sb` usa Python 3.13, criado com `uv venv --python 3.13 .venv-sb` + `uv pip install sports-betting`).
- Limitação: os dados históricos não têm a Pinnacle separada; o teste usa o modo "Consenso" (odd média sem margem) contra a odd máxima do mercado, que é otimista.

## Qualidade
- `python checar.py` antes de publicar (cerca de 30 s, sem internet e sem gastar cota): confere código, critérios, rotinas do GitHub, chaves expostas e roda os testes de `testes/`.
- `git config core.hooksPath .githooks` (uma vez por computador): o `git push` só sai se a checagem passar.
- No GitHub, a rotina "Qualidade" repete a checagem a cada mudança de código.
- Regra: mudou uma conta ou um critério, muda ou cria o teste junto. Teste não usa internet, chave nem os arquivos de `dados/` (`testes/apoio.py` impede).
- Uma mudança de cada vez durante o teste de 15 dias, para dar para saber o que mudou o resultado.
