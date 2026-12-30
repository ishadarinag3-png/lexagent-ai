FROM python:3.12-slim

RUN useradd --create-home --shell /bin/bash lexagent
WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -c requirements.txt fastapi uvicorn pydantic httpx pypdf python-multipart asn1crypto cryptography google-antigravity mcp

COPY lexagent ./lexagent
COPY frontend ./frontend
RUN mkdir -p /app/data && chown -R lexagent:lexagent /app

USER lexagent
ENV LEXAGENT_HOST=0.0.0.0
ENV LEXAGENT_PORT=8090
ENV LEXAGENT_FREE_TIER_ONLY=true
ENV LEXAGENT_ALLOW_PREVIEW=false
EXPOSE 8090

CMD ["sh", "-c", "uvicorn lexagent.api:app --host 0.0.0.0 --port ${PORT:-8090}"]
