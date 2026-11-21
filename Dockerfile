FROM python:3.12-slim

RUN useradd -m -u 1000 user
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY garmin_mcp.py server_http.py ./

USER user
ENV PORT=7860
EXPOSE 7860
CMD ["python", "server_http.py"]
