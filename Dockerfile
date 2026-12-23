FROM python:3.11-slim

WORKDIR /app

COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app ./app
COPY backend/knowledge_base ./knowledge_base
COPY backend/static/SYRA_Assessment_Questions_and_Logic(Questions).csv ./static/SYRA_Assessment_Questions_and_Logic(Questions).csv
COPY SYRA_Frontend.html ./static/index.html
COPY adaptive_intake_embed.js ./static/adaptive_intake_embed.js
COPY v3_assessment_embed.js ./static/v3_assessment_embed.js
COPY SYRA_Adaptive.html ./static/adaptive.html
COPY aira_risk_framework.json ./static/aira_risk_framework.json

# Build the RAG FTS index into the image (source docs + manifest only; no runtime write needed).
RUN python -m app.rag.ingest

# Writable data dir for OpenShift PVC (SQLite + admin document library). Render keeps using /tmp via env.
RUN mkdir -p /data/admin_library/uploads && chmod -R 0777 /data

ENV PYTHONUNBUFFERED=1
# Default for OpenShift PVC (/data). Local/Render can override to ./aira.db or /tmp.
ENV DATABASE_URL=sqlite:////data/aira.db
ENV RAG_INDEX_PATH=knowledge_base/aira_knowledge.sqlite3

EXPOSE 8000
# proxy-headers + keep-alive: better reuse behind OpenShift edge TLS (no app logic change).
CMD uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips="*" --timeout-keep-alive 75
