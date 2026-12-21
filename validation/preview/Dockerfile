FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2
ARG TARGETARCH
RUN test "$TARGETARCH" = amd64 && test "$(uname -m)" = x86_64
COPY pypsa.txt /opt/pypsa.txt
RUN python -m venv /opt/py && /opt/py/bin/python -m pip install --no-cache-dir -r /opt/pypsa.txt && /opt/py/bin/python -m pip check
RUN python -m venv /opt/mcp && /opt/mcp/bin/python -m pip install --no-cache-dir 'mcp==1.30.0' && /opt/mcp/bin/python -m pip check
