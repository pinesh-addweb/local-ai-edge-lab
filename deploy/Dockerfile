# The books server: Python and nothing else (no packages to install, no known-vulnerable ones to update).
FROM python:3.12-slim
LABEL app=ai-edge-books
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 ACCOUNTS_DIR=/data BACKUP_DIR=/backups BIND=0.0.0.0 PORT=8080 BEHIND_PROXY=1 HOME=/tmp
WORKDIR /app
COPY pi-server/ pi-server/
RUN python -m compileall -q pi-server
USER 1000:1000
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=4)"]
CMD ["python", "pi-server/server.py"]
