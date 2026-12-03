# Runbook — bazarr_autotranslate

## Triagem

```sh
ssh root@192.168.1.2
docker ps -a --filter name=bazarr_autotranslate
docker logs bazarr_autotranslate --tail 50
```

- **Loop de erro de conexão** → Bazarr é a dependência dura
  (`docker ps --filter name=bazarr`, UI em `192.168.1.2:6767`). Com o Bazarr
  de volta, o daemon se recupera sozinho no próximo scan (5 min).
- **Legenda não aparece pra um item específico** → provavelmente cooldown
  (1h por vídeo) ou `MIN_SCORE` alto demais pro que existe online. Conferir
  no log o estágio em que o item parou; o pipeline é o do README.
- **Tradução travada** → Lingarr (`docker logs lingarr`); transcrição
  travada → provider WhisperAI configurado no Bazarr (subgen). O daemon só enfileira
  via API do Bazarr — o gargalo real aparece no log DELES.
- 🔴 **"Translation finished" no log do daemon NÃO prova tradução.** O
  `PATCH /api/subtitles?action=translate` do Bazarr é assíncrono e devolve
  204 na hora, mesmo quando a tradução falha depois. Prova = `.pt-BR.srt` novo
  ao lado do vídeo + `grep -E 'lingarr.*(fail|error)|Translation failed'` vazio
  em `/mnt/user/appdata/bazarr/log/bazarr.log`. Causas já vistas e fixes em
  `docs/architecture.md` § Cadeia a jusante.
- **401/403 no log** → `BAZARR_API_KEY` rotacionada. Atualizar no
  `environment` da Stack no Komodo (via `GetStack`/`UpdateStack` ou UI —
  nunca no `.env` do disco, o deploy sobrescreve) e redeployar.

Restart simples: `docker restart bazarr_autotranslate` — sem efeito colateral
(estado é em memória; itens em andamento re-entram no próximo scan).

## Deploy

Merge na `main` → `build.yml` publica `latest` + `<sha-curto>` → o job
`deploy` (ci-toolbox `deploy-now`) grava `IMAGE_TAG=<sha-curto>` na Stack e
chama `DeployStack` na hora. Merge que só mexe em doc não redeploya (gate de
diff no job). Sem janela de deploy: reiniciar não perde nada além de um ciclo.

🔴 Não conte com o `auto_update` do Komodo: ele **busca** o commit novo e
**não aplica** (03/12/2026: produção ~8 merges atrás). Com a tag pinada em
sha ele também não teria o que aplicar — quem deploya é o job.

Validar de verdade (não só o CI verde nem o "success" do Komodo):

```sh
docker inspect bazarr_autotranslate --format '{{.Config.Image}} {{.State.StartedAt}}'
# a imagem tem que ser forgejo.salaro.li/salaroli/bazarr-autotranslate:<sha do merge>
```

Re-run depois de falha transitória: `workflow_dispatch` do `build.yml` na
`main` (deploya sempre, mesmo com tag igual).

## Volume de logs (e estado)

`/mnt/nvme/appdata/bazarr-autotranslate` → `/usr/src/app/logs`. Guarda o log
**e** o `translation_attempts.json` (limite de tentativas de tradução). O
contêiner roda como **`99:100`** (nobody:users, padrão do appdata do Unraid)
desde a F2 do roadmap: o diretório e os arquivos precisam ser desse dono.

Sintoma de dono errado: crash loop com `PermissionError: ... logs/...` logo
no boot (falha ruidosa de propósito). Conserto:

```sh
chown -R 99:100 /mnt/nvme/appdata/bazarr-autotranslate
```

Volume recriado do zero herda `99:100` do diretório da imagem; o bind mount
de um diretório que já existe no host, não.

## Rollback

```sh
# 1. achar o sha-curto anterior (git log da main = tags no registro)
# 2. na Stack do Komodo: IMAGE_TAG=<sha-curto> e Deploy
```

O próximo merge na `main` volta a pinar o sha novo — rollback dura até lá.

## CI

`build.yml` tem `workflow_dispatch` — falha transitória re-roda por dispatch,
não precisa de commit vazio. Debug de CI: `padrao-cicd.md` §8.
