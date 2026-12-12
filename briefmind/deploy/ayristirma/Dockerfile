FROM python:3.12-slim-bookworm
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1 PYANNOTE_METRICS_ENABLED=0 HF_HOME=/tmp/hf HOME=/tmp OMP_NUM_THREADS=2
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libsndfile1 libgomp1 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY servis.py .
USER 1001
EXPOSE 8080
CMD ["uvicorn","servis:app","--host","0.0.0.0","--port","8080","--no-access-log","--workers","1"]
