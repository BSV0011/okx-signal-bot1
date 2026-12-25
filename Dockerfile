FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install -q --no-cache-dir -r requirements.txt
COPY *.py /app/
RUN python -m unittest discover -q
CMD ["python", "/app/railway_start.py"]
