FROM node:20-slim AS frontend-build
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS backend
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY alembic.ini .
COPY alembic/ alembic/
COPY app/ app/
COPY nfse_core/ nfse_core/
COPY nfe_core/ nfe_core/
COPY scripts/ scripts/
COPY --from=frontend-build /frontend/dist/ frontend/dist/

EXPOSE 8000

# A API aplica as migrações pendentes antes de subir: deploy nenhum sai com o
# banco atrasado em relação ao código. Se a migração falhar, a API não sobe
# (melhor que rodar código novo contra colunas que não existem). O worker usa
# a mesma imagem com comando próprio no Easypanel e não migra -- só a API,
# para não haver duas migrações concorrentes.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
