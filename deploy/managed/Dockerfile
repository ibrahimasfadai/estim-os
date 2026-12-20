FROM --platform=$BUILDPLATFORM oven/bun:1.4.5@sha256:3aa040e5445efa09d75bb428a64ba50db13e2b3ac9b6b0c7f145615f62b2ee18 AS bun
FROM --platform=$BUILDPLATFORM node:24-slim@sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202 AS browser
COPY --from=bun /usr/local/bin/bun /usr/local/bin/bun
WORKDIR /app
ENV DO_NOT_TRACK=1
COPY app/package.json app/bun.lock ./
RUN bun install --frozen-lockfile
COPY app/ ./
RUN --network=none VITE_ESTIM_API=/ bun run build && test ! -e dist/b

FROM python:3.12-slim@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14
WORKDIR /estim
COPY requirements.txt .
RUN pip install --no-cache-dir --disable-pip-version-check --require-hashes --only-binary=:all: -r requirements.txt
COPY api/*.py api/
COPY --from=browser /app/dist app/dist/
COPY deploy/managed/start.sh .
ENV ESTIM_DATA=/tmp/estim
USER nobody
CMD ["/bin/sh", "start.sh"]
