# Versão fixa: o Renovate propõe o bump como PR (nunca `latest`/`3.12` flutuante).
FROM python:3.12.16-alpine3.24

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /usr/src/app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Só o código: o .dockerignore é allowlist (sem .git, docs/, .env).
COPY *.py ./

# 99:100 = nobody:users, o dono padrão do appdata no Unraid. O volume de logs
# (que também guarda translation_attempts.json) precisa ser desse dono — ver
# docs/runbook.md. O diretório nasce com esse dono pra volume novo herdar.
RUN mkdir -p logs && chown 99:100 logs
USER 99:100

CMD [ "python", "main.py" ]
