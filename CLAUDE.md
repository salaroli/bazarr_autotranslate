# bazarr_autotranslate

Daemon que preenche legendas faltando no Bazarr: busca nos providers,
transcreve (whisperai/subgen) e traduz (Lingarr → Gemini). Fork do projeto
original, mantido aqui. README = como funciona; `docs/` = estado e decisões.

## Mapa

| Quando | Leia |
|---|---|
| Algo não traduz / custa demais / Lingarr, Gemini, subgen | `docs/architecture.md` § Cadeia a jusante (armadilhas medidas) |
| Operar, deployar, rollback, volume | `docs/runbook.md` |
| O que já foi feito e o que falta | `docs/roadmap.md` |

## Regras

- **Merge na `main` = deploy** (job `deploy`, `IMAGE_TAG=<sha>`); merge só de
  doc não redeploya. Sem janela: o daemon não tem usuário conectado.
  Prove pelo artefato (`docker inspect ... .Config.Image`), não pelo CI.
- **A `main` exige `build / test`** (ruff + pytest **dentro da imagem**,
  `docker build --target test .`), inclusive para admin. Mudou comportamento
  → teste novo **com controle negativo** (bug plantado tem que ficar vermelho).
- **As chamadas ao Bazarr são assíncronas** (ms, inclusive whisperai):
  "Translation finished" não prova nada. Prova = sumir do `wanted`.
- **Falha de tradução custa dinheiro a cada retentativa** → o limite de
  `attempts.py` é a proteção de custo; não afrouxe sem medir.
- Contêiner roda como `99:100`; o volume de logs/estado precisa desse dono.
- Segredos (`BAZARR_API_KEY`, `DISCORD_WEBHOOK_URL`) só como Variable do
  Komodo na Stack. URL de webhook **é** segredo: `httpx`/`httpcore` ficam em
  WARNING (o INFO deles imprime a URL).
- Renovate: não feche PR dele na mão (ele passa a ignorar a atualização);
  peça rebase pela caixinha `rebase-check`.
