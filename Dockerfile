FROM python:3.14.10-slim
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates build-essential && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/fcc
COPY . /opt/fcc
RUN SETUPTOOLS_SCM_PRETEND_VERSION=0.1.0 pip install --no-cache-dir .
RUN useradd --create-home --uid 10001 fcc
USER fcc
ENV HOME=/home/fcc PORT=10000 PYTHONUNBUFFERED=1
EXPOSE 10000
CMD ["python", "-u", "/opt/fcc/nexhealth_proxy.py"]
