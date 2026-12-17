FROM python:3.12-slim
RUN pip install --no-cache-dir uv==0.13.6
WORKDIR /app
ENV UV_PROJECT_ENVIRONMENT=/opt/venv
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
RUN useradd --create-home appuser
USER appuser
ENV PATH=/opt/venv/bin:$PATH
EXPOSE 8000
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
