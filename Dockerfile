
# Base image: Python 3.11
FROM python:3.11-slim-bookworm

# Python and container settings
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    JOB_HUNTER_DB=sqlite

# Application directory
WORKDIR /app

# Install application dependencies
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt

# Install the public AWS RDS CA bundle for verified Aurora TLS
RUN python -c "import pathlib, urllib.request; p=pathlib.Path('/usr/local/share/ca-certificates/rds-global-bundle.pem'); p.parent.mkdir(parents=True, exist_ok=True); urllib.request.urlretrieve('https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem', p); assert b'BEGIN CERTIFICATE' in p.read_bytes()"

ENV AURORA_SSL_CERT=/usr/local/share/ca-certificates/rds-global-bundle.pem

# Copy application source
COPY . .

# Create a non-root user and writable data directory
RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /app/data \
    && chown -R appuser:appuser /app

USER appuser

# Streamlit application port
EXPOSE 8501

# Check that Streamlit is responding
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health', timeout=3)"

# Start the Streamlit application
CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
