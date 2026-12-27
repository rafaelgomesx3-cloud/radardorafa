#!/usr/bin/env bash
# Traz para a pasta do turno os cantos e a placa (vivo.py): primeiro os do repositório privado; os que ainda estiverem em dados/, do
# tempo em que ficavam no projeto público, só completam o que o privado não tem.
# uso: bash trazer_vivo.sh <cópia do radar-stats> <pasta do turno>
mkdir -p "$2/cantos"
for f in cantos/placares.json placa.json; do
  for d in "$1/ao_vivo" dados; do
    if [ ! -f "$2/$f" ] && [ -f "$d/$f" ]; then cp "$d/$f" "$2/$f"; echo "$f: veio de $([ "$d" = dados ] && echo público || echo privado)"; fi
  done
done
for d in dados/cantos/*/; do if [ -d "$d" ]; then cp -r "$d" "$2/cantos/"; fi; done   # a junção do fim ignora o que o privado já tiver
exit 0
