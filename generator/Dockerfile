FROM python:3.11-slim
WORKDIR /opt/kinda/generator
COPY pyproject.toml ./
COPY kinda_sim ./kinda_sim
RUN pip install --no-cache-dir ".[kafka]"
ENV KINDA_CONFIG_DIR=/opt/kinda/config
ENTRYPOINT []
CMD ["python", "-m", "kinda_sim.producer", "--help"]
