FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --system --uid 1000 livefeed && mkdir /data && chown livefeed /data
COPY server server
COPY ui ui
USER livefeed
ENV ADMIN_DATA=/data PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8080
CMD ["python", "-m", "server.app"]
