# Versão fixa: o Renovate propõe o bump como PR (nunca `latest`/`3.12` flutuante).
FROM python:3.12.16-alpine3.24 AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /usr/src/app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Estágio de teste: ruff + pytest com o MESMO Python e as MESMAS libs da
# imagem de produção. Sem isto, o CI testava com o Python do runner e um bump
# da imagem base passava sem ser testado (#29, 3.12 → 3.15, 03/12/2026).
FROM base AS test
COPY requirements-dev.txt pyproject.toml ./
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY *.py ./
COPY tests ./tests
RUN ruff check . && pytest -q -p no:cacheprovider

FROM base AS runtime
# Só o código: o .dockerignore é allowlist (sem .git, docs/, .env).
COPY *.py ./

# 99:100 = nobody:users, o dono padrão do appdata no Unraid. O volume de logs
# (que também guarda translation_attempts.json) precisa ser desse dono — ver
# docs/runbook.md. O diretório nasce com esse dono pra volume novo herdar.
RUN mkdir -p logs && chown 99:100 logs
USER 99:100

CMD [ "python", "main.py" ]
