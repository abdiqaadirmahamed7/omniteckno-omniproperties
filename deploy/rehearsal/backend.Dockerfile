FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app/backend

COPY backend/requirements.txt .
COPY backend/requirements-production.txt .

RUN pip install --no-cache-dir -r requirements-production.txt

COPY backend/ .

RUN groupadd --system omni \
    && useradd --system --gid omni \
       --create-home --home-dir /home/omni omni \
    && mkdir -p /app/backend/staticfiles \
    && chown -R omni:omni /app /home/omni

ENV HOME=/home/omni

USER omni

EXPOSE 8000

CMD ["gunicorn", "config.wsgi:application", \
     "--bind", "0.0.0.0:8000", \
     "--workers", "2", \
     "--timeout", "60", \
     "--access-logfile", "-", \
     "--error-logfile", "-"]