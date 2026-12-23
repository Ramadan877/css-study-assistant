FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY docker/requirements-api.txt /app/docker/requirements-api.txt
RUN python -m pip install --no-cache-dir -r /app/docker/requirements-api.txt

COPY src/css_assistant/ /app/src/css_assistant/
RUN test -s /app/src/css_assistant/static/index.html && \
    test -s /app/src/css_assistant/main.py

USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "main:app", "--app-dir", "/app/src/css_assistant", "--host", "0.0.0.0", "--port", "8000"]
