# One image runs every service. Built once, then the same image moves from staging to production.
FROM python:3.14-slim@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0 AS build
COPY --from=ghcr.io/astral-sh/uv:0.9@sha256:538e0b39736e7feae937a65983e49d2ab75e1559d35041f9878b7b7e51de91e4 /uv /bin/uv
WORKDIR /app
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY agentdesk ./agentdesk
RUN uv sync --frozen --no-dev --no-editable

FROM python:3.14-slim@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0
# pip isn't needed to run, and the copy inside it had a known flaw.
RUN pip uninstall -y -q --root-user-action=ignore pip && useradd --uid 10001 --no-create-home app && mkdir /data && chown app /data
COPY --from=build --chown=root:root /app/.venv /app/.venv
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 LANGSMITH_TRACING=false
ARG RELEASE=dev
ENV RELEASE=$RELEASE
USER 10001
EXPOSE 8000
ENTRYPOINT ["python", "-m", "agentdesk.serve"]
