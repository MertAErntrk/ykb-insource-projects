# YKB OpenShift imajı: kurum Python 3.11 + Oracle Client taban imajı (build.yaml'daki registrypullsecret ile çekilir).
FROM sdlc.yapikredi.com.tr/internal-docker-ops/ykb/base-images/python:3.11-oracle-client.29
USER 0
ENV PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.lock .
RUN python3 -m pip install --no-cache-dir -r requirements.lock
COPY app ./app
# OpenShift rastgele UID atar; uygulama diske yazmaz.
USER 1001
EXPOSE 8080
CMD ["python3", "-m", "uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8080"]
