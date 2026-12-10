FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

COPY pyproject.toml README.md ./
COPY app ./app

ARG API_PIP_EXTRAS=""
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir ".${API_PIP_EXTRAS}"

CMD ["python", "-m", "app.simulator"]
