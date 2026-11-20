# Python 3.11 is required by the document and AI services.
FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Install system dependencies for TTS
RUN apt-get update && apt-get install -y \
    gcc \
    g++ \
    libasound2-dev \
    portaudio19-dev \
    espeak-ng \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first for better caching
COPY requirements.txt .
RUN python --version \
    && python -m pip install --no-cache-dir -r requirements.txt \
    && python -m pip check

# Copy the rest of the application
COPY . .

# Expose port
EXPOSE 5000

# Set environment variables
ENV FLASK_ENV=production
ENV PYTHONUNBUFFERED=1

# Run the application
CMD ["python", "run_webapp.py"]
