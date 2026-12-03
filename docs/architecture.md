# Arquitetura — estado atual

O que o daemon **faz** está no `README.md` (pipeline de legendas). Este doc
cobre como o serviço vive no parque.

## Classificação

App própria, single-service, **interna e stateless** (o único volume é log).
No espectro de tiers do `~/dev/docs/padrao-cicd.md`: build próprio como tier 1,
sem os anexos de game server (não há janela de deploy — reiniciar no meio de
uma tradução só re-enfileira o item no próximo scan, o cooldown por vídeo
absorve).

## Peças

| Peça | Onde |
|---|---|
| Código | este repo (`main.py` + módulos, imagem única) |
| Build | `build.yml`: push na `main` → imagem `latest` + `<sha-curto>` no registro (`192.168.1.2:3000` — migração pro HTTPS é TODO do parque) |
| Deploy | Stack `bazarr_autotranslate` no Komodo com `poll_for_updates` + `auto_update` — merge na `main` redeploya sozinho, sem workflow de deploy |
| Config/segredo | `environment` da Stack no Komodo (Mongo — não o `.env` do disco); `BAZARR_API_KEY` vive lá, nunca no repo |
| Updates | `renovate.yml` diário (base image e deps via `config:recommended`) |
| Rede | `mediaproxy` (externa) — fala com o `bazarr` por nome de container |
| Logs + estado | `/mnt/nvme/appdata/bazarr-autotranslate` (bind; log e `translation_attempts.json`; dono `99:100`) |

## Dependências de runtime

Tudo via API do Bazarr (`BAZARR_BASE_URL`): o daemon **não** fala direto com
Lingarr nem WhisperAI — pede pro Bazarr, que orquestra os providers dele.
Bazarr fora do ar = daemon inofensivo em loop de erro; Lingarr/Whisper fora
do ar = estágio correspondente do pipeline falha e o item fica pra próxima.

## Cadeia a jusante (estado de 2026-10-24)

O daemon não fala com estes serviços, mas é o resultado deles que ele cobra:

| Estágio | Quem faz | Config que importa |
|---|---|---|
| Tradução | Bazarr `translator_type: lingarr` → Lingarr (`:9877`, repo `salaroli/lingarr`) → **Gemini** `gemini-3.5-flash-lite`, fallback **por linha** pro Google Tradutor e depois pro Microsoft, ambos gratuitos (`SERVICE_TYPE=["gemini","google","microsoft"]`) | `lingarr_url` no Bazarr **sem `/` final**; prompt na tabela `settings` do Lingarr |
| Transcrição | Bazarr provider `whisperai` → **subgen** (`:9876`, repo `salaroli/subgen`) na RTX 2080 SUPER | `NVIDIA_VISIBLE_DEVICES` = UUID da 2080 |

Até 2026-08-29 a tradução ia pro ollama local e o subgen usava uma 3090; as
duas GPUs morreram e a cadeia ficou quebrada em silêncio até 24/10.

Armadilhas medidas (o porquê de cada config acima):

- **`lingarr_url` com `/` final** vira `//api/translate/content`; o Lingarr
  devolve o HTML da SPA com **200** e o Bazarr loga `Expecting value: line 1
  column 1`. Nada traduz, e nada aponta pra URL.
- **O Gemini recusa algumas falas com `PROHIBITED_CONTENT`** e esse filtro
  **não desliga** com `safetySettings` `BLOCK_NONE`/`OFF`. Sem o fallback, uma
  linha recusada derruba o episódio inteiro (`Invalid or empty response from
  Gemini API`: o Lingarr descarta o `promptFeedback`, então o log não diz o
  motivo; reproduzir a chamada à mão mostra `blockReason`).
- **O bloqueio é da ENTRADA, e só olha a mensagem do usuário** (medido
  03/12/2026, `gemini-3.5-flash-lite`). Caso real: *No Other Choice* (2025),
  `"Can we go in with him?\nHe's still just a kid."`: bloqueia 3/3 com o
  prompt de sistema, sem ele e com `safetySettings` `OFF`; cada frase
  sozinha passa. Reescrever o **prompt de sistema não resolve**. O que
  resolve é emoldurar a fala **na mensagem do usuário** (`AI_USER_PROMPT` no
  compose do `lingarr`): `Subtitle line to translate (dialogue from a film or
  TV show):` + a fala entre `<<<`/`>>>`. Lote de 81 falas reais × 2 rodadas:
  0 bloqueios, 0 delimitador vazado, 0 linha juntada (a moldura atual: 1
  bloqueio em 81). **Sem delimitador** a moldura junta as 2 linhas da fala em
  1 (2 a 3 em 81, 2 rodadas): o `<<<`/`>>>` não é enfeite. Em produção
  (03/12, pós-deploy, `/api/translate/line` do Lingarr): a fala sai pelo
  Gemini 3/3.
- **O filtro não é de palavrão, e é raro.** 20 falas pesadas de filme
  (sexo explícito, ofensa, violência, criança em contexto ambíguo) × 3: **0
  bloqueios** com a fala crua; só a fala do *No Other Choice* bloqueia. As
  falas de Rick and Morty que bloqueavam em 10/2026 hoje passam cruas: o
  filtro muda com o tempo. No histórico do Lingarr de 21/11 a 03/12 foram
  67 bloqueios em 9.910 linhas, **todos da mesma fala**. Mandar o prompt
  inteiro na mensagem do usuário empata com a moldura curta (0 bloqueios,
  0 problemas no lote) e **dobra os tokens de entrada** (900 vs 467: o Lingarr
  manda o `systemInstruction` de qualquer jeito). Como o filtro não é
  previsível, a garantia vem da cascata (`google` → `microsoft`) e do limite
  de tentativas, não do prompt.
- **3º degrau `microsoft`:** testado do Unraid com a imagem de produção num
  Lingarr descartável (SQLite + `POST /api/auth/onboarding`
  `{"enableUserAuth":"false"}`): mantém quebra de linha e `<i>`. `bing` junta
  as 2 linhas em 1 e `yandex` devolve `< / i>`: não usar.
- **Prompt do Lingarr:** só existem `{lineToTranslate}`, `{sourceLanguage}`,
  `{targetLanguage}`, `{contextBefore}`, `{contextAfter}`. Placeholder
  desconhecido vai literal pro modelo. Tags em volta da fala já vazaram pra
  saída (28/32 linhas ruins, medição anterior a 03/12 com outro formato de
  tag); o `<<<`/`>>>` acima vazou 0/162. Mudou a moldura: refaça o lote.
- 🔴 **Falha de tradução custa dinheiro a cada retentativa** (01-02/12/2026,
  alerta de 100% do orçamento de R$ 50 no 2º dia do mês). O fallback pro Google
  Tradutor também falhou (429), a legenda ficou em `wanted`, e o daemon
  reenfileirou a cada hora; o **Bazarr ainda refaz 3× cada pedido** ao
  Lingarr (:52/:04/:15). Resultado: 121 requisições do mesmo filme, ~1168
  linhas pagas em cada; 88-97 por episódio de *My Name is Farah*. Fix:
  `TRANSLATION_MAX_ATTEMPTS` (backoff ×2, desiste por 7 dias, contador em
  `logs/translation_attempts.json`), ver README.
- **Contexto no prompt (desde 24/10, conteúdo do PR #15):** o Lingarr manda
  2 falas antes e 2 depois (`ai_context_before/after`), mas elas só chegam ao
  modelo se o prompt tiver `{contextBefore}`/`{contextAfter}` — e até 24/10
  não tinha, então o contexto nunca foi usado. Agora o `ai_prompt` termina
  com um bloco de contexto e a regra "traduza TODAS as linhas da mensagem".
  A/B cego em 150 falas (juiz Sonnet, controle Gemini×Gemini = 22×22): esse
  formato venceu 42×20, erros de gênero 11→2, zero fala cortada. O layout que
  a doc do Lingarr recomenda (contexto no `ai_user_prompt` com
  `[Context-Before]`/`[Target-to-Translate]`) e contexto sem a regra das
  linhas **cortavam a 2ª linha da legenda** (33/89 e 40/89) — não usar. Em
  episódio real (Locked Up S01E03/E10): 0 vazamento, legendas que perdiam uma
  linha 113→27 e 86→23, trocas de gênero julgadas 18 certas × 5 erradas (os
  erros são quase todos o vocativo "darling" em telefonema). Linhas que o
  Gemini bloqueia vão pro Google/Microsoft, que **não usam contexto** — essas
  seguem sem correção de gênero. Backups do prompt em
  `/mnt/user/appdata/lingarr/ai_prompt.bak-20261024*.txt`. Legendas
  traduzidas antes de 24/10 seguem com o prompt antigo (só S01E03/E10 de
  Locked Up foram refeitas).
- **Correção manual de fala:** editar o `.pt-BR.srt` **e** o `target` da
  linha em `translation_request_lines` (senão uma retradução reaproveita o
  erro). O daemon só traduz quando falta o `.pt-BR.srt`, então não
  sobrescreve. Feito em 24/10 em Locked Up S01E03 pos 492 e S01E10 pos 472
  (backups dos `.srt` em `/mnt/user/appdata/lingarr/*.pt-BR.srt.bak-20261024`).
- **O Lingarr reaproveita requisição `Completed` com as mesmas linhas-fonte.**
  Mudou prompt/modelo e quer refazer: apagar as `translation_request_lines`
  da requisição antiga, senão volta o resultado velho em ~10 s.
- **Envs do Lingarr sobrescrevem a tabela `settings` a cada boot**
  (`StartupService.ApplySettingsFromEnvironment`); o que estiver no compose
  vence a UI.
- Ruído conhecido, sem efeito: `Integration request failed: NotFound` no
  Lingarr (o Bazarr manda ID de série onde o Lingarr espera ID de episódio).

## Sem backup, de propósito

Estado = fila em memória + cooldowns em memória + logs. Perder o container
custa no máximo um ciclo de scan (5 min). Por isso não tem backup
próprio: o appdata só vai no `appdata_snapshot_backup` (snapshot ZFS, sem parar
o container). O plugin Appdata Backup, que reiniciava tudo às 04:00, foi
desinstalado em 24/10/2026.
