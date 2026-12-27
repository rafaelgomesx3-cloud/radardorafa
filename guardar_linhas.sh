#!/usr/bin/env bash
# Copia as linhas do basquete (linhas_nba.py), os cantos e a placa (vivo.py) para a cópia do repositório privado e envia.
# uso: bash guardar_linhas.sh <pasta das linhas> <cópia do radar-stats> [pasta dos cantos e da placa]
set -e
[ -d "$2/.git" ] || { echo "ERRO linhas: repositório privado não baixou"; exit 1; }   # sem isto, o git gravaria no projeto público
mkdir -p "$2/odds/basquete" "$2/ao_vivo"
if [ -d "$1" ]; then cp -r "$1"/. "$2/odds/basquete/"; fi   # um arquivo por rodada: não há junção a resolver
if [ -n "$3" ] && [ -d "$3" ]; then python vivo.py juntar "$3" "$2/ao_vivo" || echo "ERRO cantos e placa: junção falhou"; fi   # não impede as linhas
cd "$2"
git config user.name "github-actions[bot]"
git config user.email "41898733+github-actions[bot]@users.noreply.github.com"
git add -A .   # a cópia é só deste passo; pasta vazia não pode derrubar o resto
git diff --cached --quiet && exit 0
git commit -q -m "Linhas do basquete, cantos e placa"
for i in 1 2 3 4 5; do
  git pull -q --rebase && git push -q && { echo "guardado no privado; linhas do basquete: $(cat odds/basquete/*/"${GITHUB_RUN_ID:-local}".jsonl 2>/dev/null | wc -l)"; exit 0; }
  sleep $((i * 2))
done
echo "ERRO linhas: não entrou depois de 5 tentativas"; exit 1
