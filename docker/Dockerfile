FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY dashboard ./dashboard
COPY scripts ./scripts
COPY docker/start_render.sh ./start_render.sh
RUN pip install -e .
ENV ILFA_ROOT=/tmp/ilfa ILFA_API_URL=http://127.0.0.1:8000
CMD ["sh", "./start_render.sh"]