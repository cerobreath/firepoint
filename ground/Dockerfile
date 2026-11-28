# syntax=docker/dockerfile:1.7
FROM node:24-slim AS web
WORKDIR /web
COPY ground/web/package.json ground/web/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY ground/web/ ./
RUN FP_WEB_OUT=/out npx vite build

FROM python:3.12-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.5.11 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
WORKDIR /build
RUN uv venv /opt/venv
ENV VIRTUAL_ENV=/opt/venv PATH=/opt/venv/bin:$PATH
COPY pyproject.toml /build/eo/pyproject.toml
COPY src /build/eo/src
RUN --mount=type=cache,target=/root/.cache/uv uv pip install --no-deps --refresh-package firepoint-eo --reinstall-package firepoint-eo /build/eo
COPY ground/pyproject.toml /build/ground/pyproject.toml
COPY ground/src /build/ground/src
RUN rm -rf /build/ground/src/firepoint_ground/static
COPY --from=web /out /build/ground/src/firepoint_ground/static
RUN --mount=type=cache,target=/root/.cache/uv uv pip install --refresh-package firepoint-ground --reinstall-package firepoint-ground /build/ground

FROM python:3.12-slim AS runtime
RUN groupadd -r -g 10001 firepoint && useradd -r -u 10001 -g firepoint -s /sbin/nologin firepoint
COPY --from=build /opt/venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2)" || exit 1
ENTRYPOINT ["firepoint-ground"]
CMD ["api"]
