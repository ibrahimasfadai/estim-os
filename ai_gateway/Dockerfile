FROM python:3.12-slim
WORKDIR /ai_gateway
COPY serve.py model_prices.json ./
# The day and the month are counted in Stockholm time: fail the build, not a request, if the zone is missing.
RUN python -c "from zoneinfo import ZoneInfo; ZoneInfo('Europe/Stockholm')"
USER nobody
CMD ["python", "-u", "serve.py"]
