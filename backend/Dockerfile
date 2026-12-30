FROM python:3.12-slim

WORKDIR /app
COPY requirements*.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

RUN useradd --system app
USER app
ENV PYTHONUNBUFFERED=1 TF_CPP_MIN_LOG_LEVEL=3
EXPOSE 8000
# One worker: rate limits and Socket.IO sessions are kept in memory.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
