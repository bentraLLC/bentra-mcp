# syntax=docker/dockerfile:1
# Hosted Bentra MCP server (streamable HTTP + WorkOS AuthKit sign-in).
# Base images pinned by digest (Dependabot proposes new ones): a release never builds on
# whatever a runner's Docker daemon has under a tag.
FROM ghcr.io/astral-sh/uv:0.12.9@sha256:8b940d3a9d65bed080436972241af2e21c84b5e8c9193f7014ed71479ee795ff AS uv

FROM python:3.12-slim@sha256:191083cdf6c7bda8c76158983163ead5d5cf7b77cf3033e805bb0f5296f51b4b AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev

FROM python:3.12-slim@sha256:191083cdf6c7bda8c76158983163ead5d5cf7b77cf3033e805bb0f5296f51b4b
# Debian's security fixes land before the python tag is rebuilt; APT_REFRESH (the build date,
# set by the workflows) keeps a cached copy of this layer from outliving a day. pip isn't used
# at runtime (the app runs from its own venv) and its vendored packages go stale.
ARG APT_REFRESH=unset
RUN echo "apt refresh: ${APT_REFRESH}" && apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/* \
    && pip uninstall -y pip && rm -rf /usr/local/lib/python3.12/ensurepip \
    && useradd --uid 1000 --create-home --shell /usr/sbin/nologin appuser
WORKDIR /app
# Root-owned: the app user can read the code and venv but not change them. Nothing under /app
# is written at runtime (the release tests run the image with a read-only root).
COPY --from=build /app /app
ARG BENTRA_RELEASE=""
LABEL org.opencontainers.image.title="bentra-mcp" \
      org.opencontainers.image.source="https://github.com/bentraLLC/bentra-mcp" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.revision="${BENTRA_RELEASE}"
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    BENTRA_TRANSPORT=http \
    PORT=8000
USER 1000
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request,os;urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/healthz')"
ENTRYPOINT ["bentra-mcp"]
