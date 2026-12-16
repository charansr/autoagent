# One image, three processes (api, worker, beat): they share the code, so they must ship together.
FROM python:3.13-slim AS build
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.13-slim
COPY --from=build /install /usr/local
WORKDIR /srv
RUN useradd --system --uid 10001 app
COPY app app
COPY scoring scoring
COPY alembic alembic
COPY alembic.ini .
ENV PYTHONUNBUFFERED=1
USER app
# Railway sets PORT.
# FORWARDED_ALLOW_IPS: which peers uvicorn trusts for X-Forwarded-For (the per-IP rate limit reads
# it). '*' lets any client spoof the header and dodge the limit, so the default is loopback only.
# Behind Railway or any platform proxy, set it to the proxy's address range; use '*' only when the
# container is reachable solely through that trusted proxy.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD ["python", "-c", "import os,urllib.request as u; u.urlopen('http://127.0.0.1:%s/health' % os.environ.get('PORT', '8000'), timeout=4)"]
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips=\"${FORWARDED_ALLOW_IPS:-127.0.0.1}\""]
