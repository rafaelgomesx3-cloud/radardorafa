#!/usr/bin/env bash
# Grava no GitHub o que já está no "git add". Os dois robôs gravam no mesmo repositório: tenta até 5 vezes, nunca deixa o git
# parado no meio de uma junção e, se a junção estragar um JSON, vale a versão inteira de quem está gravando agora.
# --autostash: arquivo alterado e fora do "git add" não pode travar a gravação (26/12/2026: ferias_ligas.json parou a do monitor)
# uso: bash guardar.sh "mensagem"
git diff --cached --quiet && exit 0
git commit -q -m "$1" || exit 1
for i in 1 2 3 4 5; do
  meu=$(git rev-parse HEAD)
  if git pull -q --rebase --autostash -X theirs; then
    ruins=0
    for f in $(git diff --name-only "@{u}" HEAD -- 'dados/*.json'); do
      [ -f "$f" ] && ! python -c "import json,sys; json.load(open(sys.argv[1], encoding='utf-8'))" "$f" 2>/dev/null \
        && git checkout -q "$meu" -- "$f" && ruins=1 && echo "guardar: junção estragou $f, ficou a versão desta rodada"
    done
    [ "$ruins" = 1 ] && git commit -q -m "$1"
    git push -q && exit 0
  else
    git rebase --abort 2>/dev/null
  fi
  echo "guardar: tentativa $i não entrou"; sleep $((i * 2))
done
echo "ERRO guardar: nada foi gravado no GitHub depois de 5 tentativas"; exit 1
