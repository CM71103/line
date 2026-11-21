# Unequal AI backend — runs on AWS (EC2 / App Runner / ECS). Browser runs headless here; use
# BROWSER_MODE=agentcore for the AWS-managed cloud browser with live view.
FROM mcr.microsoft.com/playwright/python:v1.49.0-noble
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
ENV PORT=8080 BROWSER_HEADLESS=1 DATA_DIR=/data
VOLUME ["/data"]
EXPOSE 8080
CMD ["python", "-m", "app.main"]
