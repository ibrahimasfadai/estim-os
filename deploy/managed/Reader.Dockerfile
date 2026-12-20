FROM python:3.12-slim@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14 AS services
WORKDIR /estim
COPY requirements.txt .
RUN pip install --no-cache-dir --disable-pip-version-check --require-hashes --only-binary=:all: -r requirements.txt
COPY api/*.py api/
COPY ai_gateway/serve.py ai_gateway/model_prices.json ai_gateway/
COPY tools/managed_service.py tools/
ENV PYTHONDONTWRITEBYTECODE=1 MANAGED_LIMIT_USD=0 DAY_LIMIT_USD=0 MONTH_LIMIT_USD=0 DAY_STEP_USD=0
USER nobody
ENTRYPOINT ["python", "-I", "/estim/tools/managed_service.py"]

FROM services AS parts
CMD ["parts"]

FROM services AS gateway
CMD ["gateway"]

FROM services AS consumer
COPY pipeline/ pipeline/
COPY app/src/types/bundle.ts app/src/types/
COPY tools/managed_reader.py tools/
RUN python -I -c "import sys; sys.path.insert(0, '/estim'); import tools.managed_reader"
CMD ["consumer"]
