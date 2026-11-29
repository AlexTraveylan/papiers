FROM python:3.13-slim
RUN pip install --no-cache-dir "fastapi[standard]"
WORKDIR /app
COPY app.py test_app.py ./
COPY static ./static
ENV DATA_DIR=/data
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8090"]
