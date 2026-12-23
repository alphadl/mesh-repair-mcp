FROM python:3.12-slim AS build
WORKDIR /build
COPY pyproject.toml PYPI.md LICENSE PROVENANCE.md ./
COPY src/ src/
RUN python -m pip wheel --no-cache-dir --wheel-dir /wheels .

FROM python:3.12-slim
COPY --from=build /wheels /wheels
RUN python -m pip install --no-index --find-links=/wheels mesh-repair-mcp \
    && rm -rf /wheels \
    && useradd --uid 10001 --create-home mesh \
    && mkdir /data
USER mesh
WORKDIR /home/mesh
ENTRYPOINT ["mesh-repair-mcp"]
CMD ["--core", "--project-dir", "/data"]
