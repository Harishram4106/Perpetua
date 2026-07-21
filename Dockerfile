FROM python:3.11-slim as builder

# Install system dependencies needed for building packages (e.g. psycopg2)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    ca-certificates \
    gcc \
    libpq-dev \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Install uv for fast package management
RUN curl -LsSf https://astral.sh/uv/install.sh | sh
ENV PATH="/root/.local/bin:$PATH"

WORKDIR /app

# Copy project files
COPY pyproject.toml README.md ./

# Install dependencies (including psycopg2-binary for prod)
# We install into the system python for the builder stage so we can just copy site-packages later
RUN uv pip install --system --no-cache psycopg2-binary structlog prometheus_client
RUN uv pip install --system --no-cache .

# Copy application source code
COPY . .

# Final production stage
FROM python:3.11-slim

# Install runtime dependencies (libpq5 is needed for psycopg2)
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy python packages and binaries from builder
COPY --from=builder /usr/local/lib/python3.11/site-packages/ /usr/local/lib/python3.11/site-packages/
COPY --from=builder /usr/local/bin/ /usr/local/bin/

# Copy application code
COPY --from=builder /app /app

# Setup a non-root user
RUN useradd -m perpetua
RUN chown -R perpetua:perpetua /app
USER perpetua

# Default command (can be overridden in docker-compose for worker/orchestrator)
CMD ["uvicorn", "perpetua.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
