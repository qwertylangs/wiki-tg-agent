FROM node:22-bookworm-slim AS cli
RUN npm install -g @openai/codex@0.177.1 && cp -L /usr/lib/*/libstdc++.so.6 /tmp/libstdc++.so.6

FROM python:3.12-slim-bookworm AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY src/wiki_agent/__init__.py src/wiki_agent/rpc.py /app/wiki_agent/
WORKDIR /app

FROM base AS skills
ARG SKILLS_REV
COPY scripts/fetch_skills.py /app/
RUN python /app/fetch_skills.py

FROM base AS wiki
ARG SKILLS_REV
LABEL wiki.skills.revision=$SKILLS_REV
COPY --from=skills /app/article-capture /home/node/.agents/skills/article-capture
COPY --from=skills /app/learning-capture /home/node/.agents/skills/learning-capture
COPY --from=cli /usr/local/bin/node /usr/local/bin/node
COPY --from=cli /tmp/libstdc++.so.6 /usr/local/lib/
COPY --from=cli /usr/local/lib/node_modules/@openai/codex /usr/local/lib/node_modules/@openai/codex
RUN ldconfig && ln -s /usr/local/lib/node_modules/@openai/codex/bin/codex.js /usr/local/bin/codex \
    && useradd --uid 1000 --create-home node && install -d -o node -g node /wiki /home/node/.codex
COPY skills/wiki-agent/SKILL.md /home/node/.agents/skills/wiki-agent/SKILL.md
COPY src/wiki_agent/wiki/hooks.json /etc/codex/hooks.json
COPY src/wiki_agent/wiki/*.py /app/wiki_agent/wiki/
ENV PYTHONPATH=/app
USER node
WORKDIR /wiki
CMD ["python", "-P", "-m", "wiki_agent.wiki.server"]

FROM base AS orchestrator
COPY --from=rclone/rclone:1.76.1 /usr/local/bin/rclone /usr/local/bin/rclone
RUN install -d -o 1000 -g 1000 /wiki /state /work
COPY src/wiki_agent/orchestrator/*.py /app/wiki_agent/orchestrator/
# При make update старый клиент вызывает python orchestrator.py resume в новом образе.
RUN ln -s wiki_agent/orchestrator/main.py /app/orchestrator.py
ENV PYTHONPATH=/app
USER 1000:1000
CMD ["python", "orchestrator.py"]

FROM base AS bot
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src/wiki_agent/bot.py /app/wiki_agent/
USER 1000:1000
CMD ["python", "-m", "wiki_agent.bot"]
