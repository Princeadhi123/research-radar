FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY radar radar
COPY web web
COPY content content
RUN useradd --system radar && mkdir -p data && chown radar data
USER radar
ENTRYPOINT ["python", "-m", "radar.cli"]
CMD ["serve", "--host", "0.0.0.0", "--port", "8765"]
