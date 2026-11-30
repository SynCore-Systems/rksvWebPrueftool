FROM python:3.14-alpine
WORKDIR /app
# The BMF verification JARs (V1.1.1) target Java 8 – keep that runtime.
# apk upgrade: pull distro fixes the base image does not have yet (e.g. zlib 1.4, 2026-11-16).
RUN apk upgrade --no-cache && apk add --no-cache openjdk8-jre-base tzdata
RUN mkdir -p /opt/tools /data && chmod 755 /data
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
COPY templates templates
COPY static static
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD wget --quiet --tries=1 --spider http://127.0.0.1:8080/health || exit 1
CMD ["python", "app.py"]
