FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PYTHONPATH=/app/src
ENV PORT=10000
ENV TRADING_MODE=DEMO
ENV EXECUTION_MODE=PAPER
ENV STRATEGY_MODE=GROK
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
EXPOSE 10000
CMD ["python", "-m", "sonfack_sfk.main"]
