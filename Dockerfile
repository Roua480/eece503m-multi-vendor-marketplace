FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home appuser
COPY marketplace marketplace
COPY gateway gateway
COPY shared shared
COPY config config
COPY migrations migrations
COPY docs docs
COPY scripts scripts
COPY alembic.ini ./
USER appuser
CMD ["python", "scripts/start.py", "marketplace"]
