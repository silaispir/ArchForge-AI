FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/archforge ./archforge
COPY backend/alembic.ini ./
COPY backend/alembic ./alembic
RUN useradd --create-home archforge
USER archforge
EXPOSE 8010
CMD ["uvicorn", "archforge.app:app", "--host", "0.0.0.0", "--port", "8010"]
