# Workers that start sandboxes. They need the Docker command, so they are a separate image from the public website.
FROM docker:29-cli AS cli
FROM python:3.12-slim
COPY --from=cli /usr/local/bin/docker /usr/local/bin/docker
WORKDIR /app
COPY requirements.txt deploy/constraints.txt ./
RUN pip install --no-cache-dir -r requirements.txt -c constraints.txt && pip check && pip uninstall -y -q --root-user-action=ignore pip
COPY radar radar
ENTRYPOINT ["python", "-m", "radar.cli"]
CMD ["work", "--kinds", "build,pilot", "--workers", "2"]
