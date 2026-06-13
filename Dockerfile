FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DEBIAN_FRONTEND=noninteractive

# TeX Live (French babel + recommended packages) + latexmk + git for installs.
# This adds ~700MB. Cloud Run Jobs have no image-size limit (vs. CR Services).
RUN apt-get update && apt-get install -y --no-install-recommends \
        latexmk \
        texlive-latex-recommended \
        texlive-fonts-recommended \
        texlive-lang-french \
        texlive-latex-extra \
        ca-certificates \
        curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml ./
COPY shared ./shared
COPY jobs ./jobs
COPY cvs ./cvs

# Container CVs live at /app/cvs, baked from local cvbz at deploy time.
ENV CV_BASE_DIR=/app/cvs

RUN pip install -e .

# Default: run the cron-friendly entrypoint. Cloud Scheduler will invoke this
# every 30 min; the 8h gate inside `discover` keeps scraping rate sane.
CMD ["python", "-m", "jobs.pipeline", "run-all"]
