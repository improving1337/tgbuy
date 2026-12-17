FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN --mount=type=bind,source=wheels,target=/wheels \
    if ls /wheels/*.whl >/dev/null 2>&1; then export PIP_NO_INDEX=1 PIP_FIND_LINKS=/wheels; fi; \
    python -m pip install --no-cache-dir -r requirements.txt && useradd -m store
COPY --chown=store:store shop shop
COPY --chown=store:store alembic.ini pytest.ini ./
COPY --chown=store:store migrations migrations
COPY --chown=store:store tests tests
USER store
CMD ["sh","-ec","alembic upgrade head && python -m shop.seed && exec python -m shop.main"]
