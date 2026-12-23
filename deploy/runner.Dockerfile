# Workers that start sandboxes. They need the Docker command, so they are a separate image from the public website.
FROM docker:28-cli AS cli
FROM python:3.12-slim
COPY --from=cli /usr/local/bin/docker /usr/local/bin/docker
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY radar radar
ENTRYPOINT ["python", "-m", "radar.cli"]
CMD ["work", "--kinds", "build,pilot", "--workers", "2"]
