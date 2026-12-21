FROM node:22-bookworm-slim AS cli
RUN npm install -g @openai/codex@0.177.1 && codex --version

FROM python:3.12-slim-bookworm
COPY --from=cli /usr/local/bin/node /usr/local/bin/node
COPY --from=cli /usr/local/lib/node_modules/@openai/codex /usr/local/lib/node_modules/@openai/codex
RUN ln -s /usr/local/lib/node_modules/@openai/codex/bin/codex.js /usr/local/bin/codex \
    && codex --version
WORKDIR /app
COPY requirements-test.txt .
RUN pip install --no-cache-dir -r requirements-test.txt
ENV HOME=/home/wiki WIKI_DENIED_FILE=/app/control PYTHONDONTWRITEBYTECODE=1 PYTEST_ADDOPTS="-p no:cacheprovider"
RUN useradd -m wiki && install -d -m 700 -o wiki -g wiki /home/wiki/.codex \
    && printf 'synthetic\n' > control && chmod 600 control
COPY skills/wiki-agent/SKILL.md /home/wiki/.agents/skills/wiki-agent/SKILL.md
COPY pytest.ini .
COPY tests/ tests/
RUN install -d -o wiki -g wiki /wiki
USER wiki
# Только для контейнера с доверенными синтетическими данными.
RUN printf '%s\n' 'sandbox_mode = "danger-full-access"' 'approval_policy = "never"' \
    'forced_login_method = "chatgpt"' 'web_search = "disabled"' > /home/wiki/.codex/config.toml
CMD ["pytest", "-m", "e2e", "-q", "--tb=short"]
