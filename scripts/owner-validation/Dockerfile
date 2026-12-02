ARG NODE_IMAGE
ARG PYTHON_IMAGE
FROM ${NODE_IMAGE} AS node
FROM ${PYTHON_IMAGE}
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY scripts/owner-validation/requirements.txt /tmp/owner-validation-requirements.txt
RUN python -m pip install --no-cache-dir --ignore-installed --only-binary=:all: --require-hashes -r /tmp/owner-validation-requirements.txt \
    && rm /tmp/owner-validation-requirements.txt
USER 65534:65534
WORKDIR /work
