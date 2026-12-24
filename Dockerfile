FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements.txt .
RUN pip install -q --no-cache-dir -r requirements.txt
COPY bot.py okx.py strategy.py /app/
COPY railway_start.py /app/
CMD ["python", "/app/railway_start.py"]
