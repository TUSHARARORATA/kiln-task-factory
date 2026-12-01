# Builds click starting at the pinned base commit (see BASE_COMMIT and task.toml).
FROM python:3.12-slim

# "less" is needed by click's own pager tests (tests/test_utils/test_echo_via_pager.py).
RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates less \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Clone click and check out exactly the pinned commit. The build fails if the hash does not exist.
RUN git clone --quiet https://github.com/pallets/click.git /app \
 && cd /app \
 && git checkout --quiet cf19179e8e2fd54c601378cec9e0d21bb12b6fb1 \
 && test "$(git rev-parse HEAD)" = "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1" \
 && pip install --quiet -e . pytest==9.2.0
