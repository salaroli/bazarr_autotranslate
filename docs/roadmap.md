# Roadmap — bazarr_autotranslate

Aberto em 03/12/2026, depois do incidente do orçamento Gemini (PRs #17/#18).
Um item por vez, cada um num PR, e só fecha com o critério de pronto
**medido em produção** — não basta o CI verde nem o diff.

Legenda: ⬜ a fazer · 🔄 em andamento · ✅ feito (com PR e medição).

## F1 — Merge na `main` chega em produção com tag imutável ✅ (#20)

**Problema (medido 03/12):** o Komodo (`auto_update` + `poll_for_updates`)
busca o commit novo e **não aplica**: produção estava em `cb6e119`, ~8 merges
atrás, e o #17 só subiu com `DeployStack` manual. A Stack roda
`IMAGE_TAG=latest`, então não existe rollback para uma tag conhecida.

**Fazer:** passo `deploy-now --set IMAGE_TAG=<sha>` do ci-toolbox no job de
build da `main` (padrão `~/dev/docs/padrao-cicd.md` §4; exemplar `cardgrade`).
Sem janela de deploy: o daemon não tem usuário conectado e restart custa no
máximo um ciclo de scan. Corrigir o runbook, que hoje afirma o contrário.

**Pronto quando:** um merge na `main` troca o contêiner sozinho;
`docker inspect` mostra a imagem `:<sha>` do commit; `IMAGE_TAG=<sha>` no
`GetStack`; rollback testado uma vez (tag anterior → volta).

**Medido 03/12 (#20, merge `7e7bb89`):** o job `deploy` trocou o contêiner
sozinho de `:latest` para `:7e7bb89`, e o `GetStack` ficou com
`IMAGE_TAG=7e7bb89`. Rollback: `IMAGE_TAG=1aac068` + `DeployStack` →
contêiner em `:1aac068`. Volta por `workflow_dispatch` (sem commit) →
`:7e7bb89` de novo. Todos conferidos por `docker inspect`, não pelo status
do CI.

## F2 — Imagem limpa ✅ (#22)

**Problema (medido 03/12):** sem `.dockerignore`, `.git`, `docs/` e
`__pycache__` estão dentro do contêiner de produção; build local levaria um
`.env` junto. Roda como **root**. Base `python:3.12-alpine` sem versão fixa.

**Fazer:** `.dockerignore` (allowlist), usuário sem privilégio com dono no
volume de logs, base fixada por versão (Renovate propõe o bump).

**Pronto quando:** `ls /usr/src/app` no contêiner só tem o código; `id` não é
root; `translation_attempts.json` e o log continuam sendo gravados no volume.

**Medido 03/12 (#22, merge `43ef204`, deploy automático da F1):** `id` =
`uid=99 gid=100`; `/usr/src/app` só com os `.py`, `requirements.txt` e
`logs`; log gravado como `99:100` no volume no boot do contêiner novo, 0
restarts. Volume de produção passou por `chown -R 99:100` antes do merge.
Controle negativo local: volume do root → `PermissionError` no boot.

## F3 — CI testa, não só builda ✅ (#24, complemento #30)

**Problema:** o `build.yml` só faz `docker build`. Zero teste, zero lint. A
simulação que validou o #17 ficou fora do repo.

**Fazer:** `tests/` com `pytest` (limite de tentativas, persistência, poda,
`wanted` ilegível, filme que traduz) + `ruff`; job que roda antes do build e
bloqueia o PR (status check obrigatório na branch protection).

**Pronto quando:** um PR com bug plantado (controle negativo) fica vermelho;
o mesmo PR sem o bug fica verde.

**Medido 03/12 (#24, merge `e78f062`):** job `test` (ruff + 9 testes) antes do
build; deploy automático em `:e78f062`. Branch protection `main`: exige
`build / test (pull_request)` e `build / build (pull_request)`,
`apply_to_admins: true`. Controle negativo: PR #25 com bug plantado (Bazarr
ilegível zerando contadores) → `test` vermelho → merge pela conta admin deu
**405** "Not all required status checks successful"; PR fechado. Mutação
local: 3 bugs plantados, 3 pegos. ⚠ O Forgejo marca como `success` o job
pulado por `needs` (o `build` do #25 apareceu verde): quem bloqueia é o `test`.

## F4 — Renovate volta a propor ✅ (#27, #30)

**Problema (medido 03/12):** roda todo dia com `success`, mas o PR #10
(anyio, 20/09) está aberto e `prConcurrentLimit: 1` impede qualquer outro há
2,5 meses.

**Fazer:** resolver o #10; agrupar as dependências Python num PR só e
subir o limite. Com F3 no ar, o bump é testado antes do merge.

**Pronto quando:** a próxima execução abre os PRs pendentes (ou diz no log
que não há nada a propor).

**Medido 03/12:** com o agrupamento (#27) o Renovate fechou o #10 sozinho
(`autoclosed` — não feche PR do Renovate na mão: ele passa a ignorar aquela
atualização) e abriu #28 (7 deps Python) e #29 (imagem 3.12 → 3.15). Dois
achados no caminho, corrigidos no #30:
- **#28 vermelho sem mudança de código:** o ruff 0.17 liga I/UP por padrão.
  Regras agora declaradas no `pyproject.toml`.
- **#29 verde sem prova:** o job `test` usava o Python do runner, não o da
  imagem. Agora é um estágio `test` do Dockerfile (`docker build --target
  test`); controle negativo local com bug plantado derruba o build.

Os dois rebaseados (caixinha `rebase-check` + dispatch do Renovate; ele só
rebaseia sozinho com conflito) e mergeados um de cada vez. O #29 foi
testado já em cima das deps do #28. Produção: `:656d3e8`, Python 3.15.2,
httpx 0.29, uid 99, conecta e escaneia; `wanted` vazio conferido direto na
API do Bazarr (0/0), não é cegueira do daemon. Rollback disponível:
`IMAGE_TAG=9be71c6` (3.12 + deps novas).

## F5 — Desistência chega a alguém ✅ (#32)

**Problema:** o WARNING de "desisti por 7 dias" do #17 só existe no log.

**Fazer:** aviso no Discord (User-Agent custom — o Discord dá 403 sem ele),
uma mensagem por legenda que esgotou as tentativas, sem repetir.

**Pronto quando:** uma desistência provocada de propósito chega no canal.

**Medido 03/12 (#32, `:6aae697`):** banner `Discord alert : on`; desistência
provocada DENTRO do contêiner de produção (código real, relógio simulado,
estado em `/tmp`) → webhook infra respondeu **204**, um único envio. Webhook
vem da Variable `[[NAVI_DISCORD_WEBHOOK_URL]]` na Stack (o mesmo do crowdsec e
do restic). 🔴 O teste rodou com logging em INFO e o `httpx` imprimiu a URL
inteira do webhook (= o token). O daemon não configura o root e não vazava;
mesmo assim `httpx`/`httpcore` agora ficam travados em WARNING, com teste.
Rotação do webhook: pendente com o dono.

## F6 — Tirar o que é enfeite do código ✅ (#34)

**Problema (corrigido pela medição de 03/12):** o PATCH de tradução **e** o
POST de download do provider (inclusive `whisperai`) voltam do Bazarr em
2-5 ms (log de 29/11), então os dois semáforos não serializam nada (01/12:
9 traduções no mesmo segundo; quem serializa é o `MAX_CONCURRENT_JOBS=1` do
Lingarr) e o `TRANSLATION_REQUEST_TIMEOUT=1800` só servia para um worker ficar
30 min pendurado se o Bazarr travasse. Bazarr fora no boot = `exit 0` → 7
restarts no reboot do Unraid. `CooldownCache` sem poda.
~~Cada scan baixa o `wanted` duas vezes~~ — **errado**: o
`_process_migrations` retorna antes de buscar quando a migração não está
configurada (produção). Afirmado por leitura apressada, desmentido relendo.

**Fazer:** esperar o Bazarr no boot (backoff até 5 min; 401/403 sai com
código 1); tirar os semáforos; timeout HTTP 60 s com doc honesta; poda do
cooldown.

**Pronto quando:** testes verdes (com controle negativo); em produção, o
contêiner novo sobe sem restart e conecta.

**Medido 03/12 (#34, `:79a7cf2`):** 20 testes no Python da imagem, com 3
controles negativos (auth vira espera eterna, sem backoff, sem poda: 1 falha
cada); imagem de runtime contra Bazarr inalcançável fica `running` tentando
em 5/10/20 s; produção subiu com 0 restarts, `TRANSLATION_REQUEST_TIMEOUT=60`
no contêiner, conectou.

## F7 — Faxina de doc ✅

README ainda é o do projeto original (inglês, seção Portainer); PR #15 aberto
desde 24/10, provavelmente superado pelo #18.

**Feito 03/12:** README sem as afirmações que as fases anteriores tornaram
falsas (semáforos, "chamadas levam minutos", deploy por webhook/`latest`,
seção Portainer do projeto original, timeout de 15 min) — busca por esses
termos em README + `docs/` + `CLAUDE.md` = 0. Conteúdo do PR #15 (A/B do
contexto no prompt, correção manual de fala) portado para
`architecture.md`, já que o PR estava em conflito desde 24/10. `CLAUDE.md`
do repo criado (mapa + regras), que faltava no padrão do parque.

