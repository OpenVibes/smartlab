FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1 SMARTLAB_DATA=/data
RUN apt-get update && apt-get install -y --no-install-recommends openssh-client && rm -rf /var/lib/apt/lists/*
WORKDIR /src
RUN pip install --no-cache-dir "fastapi>=0.115" "uvicorn[standard]>=0.30" "pydantic>=2.7" "httpx>=0.27" \
      "python-multipart>=0.0.9" "cryptography>=43" "mcp<2" "kaggle>=2.2" "six>=1.16" "google-colab-cli>=0.8.1,<0.9" \
      "pytest>=8" "jupyter_client>=8" "ipykernel>=6" "nbclient>=0.10" "nbformat>=5.10"
COPY pyproject.toml README.md LICENSE ./
COPY smartlab_server ./smartlab_server
COPY tests ./tests
RUN pip install --no-cache-dir --no-deps . \
 && useradd --uid 1000 --create-home smartlab \
 && mkdir -p /data && chown smartlab /data
USER smartlab
EXPOSE 8900
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s \
  CMD python -c "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:%s/api/v1/health' % os.environ.get('SMARTLAB_PORT','8900'))"
CMD ["smartlab", "serve"]
