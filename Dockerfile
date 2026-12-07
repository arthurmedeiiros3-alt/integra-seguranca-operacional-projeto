FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m -u 10001 integra
COPY app.py setup_db.py schema.sql security.py backup.py privacy_admin.py ./
COPY static ./static
RUN mkdir -p /app/data && chown -R integra:integra /app/data
USER integra
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
