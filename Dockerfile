FROM python:3.13-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && playwright install --with-deps chromium
COPY app app
COPY data data
COPY web web
# Mount a persistent volume at /srv/state (database, generated keys). On Railway: right-click the project canvas (or Ctrl+K) > volume.
# With plain Docker: docker run -v cc:/srv/state ...
ENV CARROCERTO_DB=/srv/state/carrocerto.db
EXPOSE 8000
# PORT is set by hosting platforms (Railway, Render); 8000 locally.
CMD ["sh", "-c", "mkdir -p /srv/state && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
