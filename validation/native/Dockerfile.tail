FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2
ARG TARGETARCH
RUN test "$TARGETARCH" = amd64 && test "$(uname -m)" = x86_64
COPY docker/requirements.lock /opt/requirements.lock
RUN python -m venv /opt/pp && \
    /opt/pp/bin/python -m pip install --no-cache-dir --require-hashes --only-binary=:all: -r /opt/requirements.lock && \
    /opt/pp/bin/python -m pip check
ENV PATH="/opt/pp/bin:$PATH"
WORKDIR /work
