FROM node:22-bookworm-slim AS wiki
COPY --from=python:3.12-slim-bookworm /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/ca-certificates.crt
RUN npm install -g @openai/codex@0.177.1 && install -d -o node -g node /wiki /home/node/.codex
COPY skills/wiki-agent/SKILL.md /home/node/.agents/skills/wiki-agent/SKILL.md
USER node
WORKDIR /wiki

FROM python:3.12-slim-bookworm AS sync
COPY --from=rclone/rclone:1.76.1 /usr/local/bin/rclone /usr/local/bin/rclone
RUN install -d -o 1000 -g 1000 /wiki /state
COPY sync_worker.py /app/
USER 1000:1000
