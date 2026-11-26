FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    FIELDNOTE_DATA_MODE=mock \
    FIELDNOTE_LLM_PROVIDER=mock

COPY pyproject.toml README.md LICENSE ./
COPY src ./src
COPY fixtures ./fixtures
COPY examples ./examples
COPY ui ./ui
COPY .streamlit ./.streamlit

RUN pip install --no-cache-dir ".[ui]" \
    && useradd --create-home --uid 10001 fieldnote \
    && mkdir -p /app/build \
    && chown -R fieldnote:fieldnote /app

USER fieldnote
EXPOSE 8741 8742
CMD ["python", "-m", "fieldnote", "demo"]
