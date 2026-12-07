FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    DUSTBOARD_HOME=/data \
    DUSTBOARD_HOST=0.0.0.0

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY dustboard ./dustboard
RUN pip install --no-cache-dir .

# Settings and the saved iRobot password live here; mount a volume so they survive updates.
# Created and owned by the app user first, so a fresh volume is writable.
RUN mkdir /data && chown 1000:1000 /data
VOLUME /data
EXPOSE 8799
USER 1000:1000
CMD ["dustboard"]
