FROM python:3.11-alpine
WORKDIR /app
RUN apk add --no-cache curl wget bash openjdk8-jre-base
RUN mkdir -p /opt/tools /data /uploads && chmod 777 /data /uploads
COPY app.py .
RUN if [ -d templates ]; then cp -r templates . ; fi || true
RUN pip install --no-cache-dir flask werkzeug
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD wget --quiet --tries=1 --spider http://localhost:8080/health || exit 1
CMD ["python", "app.py"]

