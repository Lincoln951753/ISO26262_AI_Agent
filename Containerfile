FROM docker.io/library/python:3.12-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

COPY requirements.txt .

RUN python -m pip install --no-cache-dir -r requirements.txt \
    && python -m pip check

COPY agent.py .
COPY tools/ ./tools/
COPY test_data/ ./test_data/
COPY test_tool.py .

CMD ["python", "agent.py"]