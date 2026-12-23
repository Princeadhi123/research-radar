FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt deploy/constraints.txt ./
RUN pip install --no-cache-dir -r requirements.txt -c constraints.txt && pip check && pip uninstall -y -q --root-user-action=ignore pip
COPY radar radar
COPY web web
COPY content content
RUN useradd --system radar && mkdir -p data && chown radar data
USER radar
ENTRYPOINT ["python", "-m", "radar.cli"]
CMD ["serve", "--host", "0.0.0.0", "--port", "8765"]
