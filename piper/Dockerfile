FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=2
RUN pip install --no-cache-dir piper-tts==1.9.1 && useradd --uid 10001 --create-home speech
COPY service.py /service.py
COPY voices.json /voices.json
USER 10001
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:5000/health',timeout=3)"
CMD ["python", "/service.py"]
