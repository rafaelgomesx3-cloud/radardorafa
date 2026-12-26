#!/usr/bin/env bash
# Copia as linhas do basquete (linhas_nba.py) para a cópia do repositório privado e envia. Um arquivo por rodada: não há junção a resolver.
# uso: bash guardar_linhas.sh <pasta das linhas> <cópia do radar-stats>
set -e
[ -d "$2/.git" ] || { echo "ERRO linhas: repositório privado não baixou"; exit 1; }   # sem isto, o git gravaria no projeto público
mkdir -p "$2/odds/basquete"
cp -r "$1"/. "$2/odds/basquete/"
cd "$2"
git config user.name "github-actions[bot]"
git config user.email "41898733+github-actions[bot]@users.noreply.github.com"
git add odds/basquete
git diff --cached --quiet && exit 0
git commit -q -m "Linhas do basquete ao vivo"
for i in 1 2 3 4 5; do
  git pull -q --rebase && git push -q && { echo "linhas do basquete guardadas: $(cat odds/basquete/*/"${GITHUB_RUN_ID:-local}".jsonl | wc -l)"; exit 0; }
  sleep $((i * 2))
done
echo "ERRO linhas: não entrou depois de 5 tentativas"; exit 1
