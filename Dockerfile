# Образ «Цифрового механика»: собранный фронт + бэкенд + заглушки заказчика.
# PDF руководств и индекс в образ НЕ входят: монтируются томами (см. deploy/docker-compose.yml).
FROM node:22-slim AS front
WORKDIR /front
COPY frontend/package.json frontend/package-lock.json ./
# Необязательный сертификат прокси (корпоративная сеть): docker build --secret id=ca,src=ca.crt
RUN --mount=type=secret,id=ca,required=false \
    if [ -f /run/secrets/ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/ca; fi; npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements.txt ./requirements.txt
COPY mock/requirements.txt ./mock-requirements.txt
RUN --mount=type=secret,id=ca,required=false \
    if [ -f /run/secrets/ca ]; then export PIP_CERT=/run/secrets/ca; fi; pip install -r requirements.txt -r mock-requirements.txt
COPY backend ./backend
COPY scripts ./scripts
COPY mock ./mock
COPY --from=front /front/dist ./frontend/dist
ENV MANUALS_DIR=/manuals INDEX_DIR=/app/data/index DB_PATH=/app/data/mechanic.sqlite3 AGENT_LOG_PATH=/app/logs/agent.jsonl
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "8000"]
