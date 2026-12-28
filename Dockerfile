FROM python:3.13.18-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY bot/ bot/

USER 10001:10001
# the bot writes /tmp/heartbeat every 30 s while it is connected and has its role message
HEALTHCHECK --interval=60s --timeout=5s --start-period=60s --retries=3 \
  CMD ["python", "-c", "import pathlib,sys,time; p=pathlib.Path('/tmp/heartbeat'); sys.exit(0 if p.exists() and time.time()-int(p.read_text())<120 else 1)"]
CMD ["python", "-m", "bot"]
