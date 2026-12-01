FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements-api.txt .
RUN pip install --no-cache-dir -r requirements-api.txt
COPY grid_forecast ./grid_forecast
COPY artifacts ./artifacts
ENV GRID_ARTIFACT_DIR=/app/artifacts
RUN useradd --uid 10001 --create-home appuser
USER appuser
EXPOSE 8000
CMD ["uvicorn", "grid_forecast.api:app", "--host", "0.0.0.0", "--port", "8000"]
