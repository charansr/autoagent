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
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
