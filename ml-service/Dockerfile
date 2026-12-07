FROM python:3.12-slim

WORKDIR /app

# LightGBM needs the OpenMP runtime, the slim image doesn't have it
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .