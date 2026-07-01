FROM python:3.11-slim
WORKDIR /app
COPY cloud_control_server.py .
COPY requirements_cloud.txt .
RUN pip install -r requirements_cloud.txt
ENV PORT=8080
CMD ["gunicorn", "cloud_control_server:app", "--bind", "0.0.0.0:8080", "--workers", "2", "--timeout", "30"]
