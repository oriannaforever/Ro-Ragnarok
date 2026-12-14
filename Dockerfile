FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
WORKDIR /app
COPY requirements.txt requirements.lock ./
RUN --network=none --mount=type=bind,source=.private/wheels,target=/wheels \
    python -m pip install --no-cache-dir --no-index --only-binary=:all: --find-links=/wheels -r requirements.txt \
    && python -m pip check
COPY --chmod=0444 analysis_tools.py build_tools.py character_state.py random_options.py tw_random_options.json engine.py gateway.py integrity.py landgris.py parity.py server.py validation.py warmup.py worker.py ./
COPY --chmod=0444 fixtures/physical.json fixtures/magic.json fixtures/verification.json ./fixtures/
RUN chmod 0555 ./fixtures
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOST=0.0.0.0 PORT=8765 RO_UPSTREAM=/native RO_ACCESS_FILE=/run/secrets/access.json
USER 10001:10001
EXPOSE 8765
HEALTHCHECK --interval=15s --timeout=4s --start-period=30s --retries=3 \
    CMD ["python","-c","import http.client; c=http.client.HTTPConnection('127.0.0.1',8765,timeout=2); c.request('GET','/readyz'); exit(c.getresponse().status != 200)"]
CMD ["python","server.py"]
