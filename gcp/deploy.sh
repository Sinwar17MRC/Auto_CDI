#!/usr/bin/env bash
# One-shot deploy: build image, push to Artifact Registry, create Cloud Run Job,
# create Cloud Scheduler entry that invokes it every 30 min.
#
# Prereqs (do these ONCE in the GCP console or via gcloud):
#   1. A GCP project with billing enabled (credits work).
#   2. APIs enabled:
#        gcloud services enable run.googleapis.com cloudscheduler.googleapis.com \
#            artifactregistry.googleapis.com cloudbuild.googleapis.com iam.googleapis.com
#   3. Region picked (we default to europe-west1 — close to Morocco, supports both
#      Cloud Run Jobs and Cloud Scheduler).
#
# Required env when running this script (in your shell):
#   PROJECT_ID    — your GCP project id
#   OPENROUTER_API_KEY
#   DATABASE_URL
#   TELEGRAM_BOT_TOKEN  (optional — but the bot won't work without it)
#   TELEGRAM_CHAT_ID    (optional)
#   GMAIL_ADDRESS       (optional)
#   GMAIL_OAUTH_CLIENT_ID + GMAIL_OAUTH_CLIENT_SECRET (optional, for Gmail drafts)
#
# Optional overrides:
#   REGION              default europe-west1
#   REPO_NAME           default auto-pfe
#   JOB_NAME            default auto-pfe-job
#   SCHEDULE            default "*/30 * * * *"  (every 30 min)
#   CV_BASE_DIR_GCS     optional gs:// URI to sync CVs from (default: bake at build)

set -euo pipefail

REGION="${REGION:-europe-west1}"
REPO_NAME="${REPO_NAME:-auto-pfe}"
JOB_NAME="${JOB_NAME:-auto-pfe-job}"
SCHEDULE="${SCHEDULE:-*/30 * * * *}"
PROJECT_ID="${PROJECT_ID:?PROJECT_ID is required}"
IMAGE="$REGION-docker.pkg.dev/$PROJECT_ID/$REPO_NAME/app:latest"

echo "==> Region:      $REGION"
echo "==> Project:     $PROJECT_ID"
echo "==> Image:       $IMAGE"
echo "==> Job name:    $JOB_NAME"
echo "==> Schedule:    $SCHEDULE"

echo
echo "==> Ensure Artifact Registry repo exists"
gcloud artifacts repositories describe "$REPO_NAME" --location "$REGION" --project "$PROJECT_ID" >/dev/null 2>&1 \
    || gcloud artifacts repositories create "$REPO_NAME" \
        --repository-format docker --location "$REGION" --project "$PROJECT_ID"

echo
echo "==> Stage local CVs into build context (./cvs)"
LOCAL_CVS="${CV_BASE_DIR_LOCAL:-$HOME/OneDrive/Bureau/cvbz}"
if [ ! -d "$LOCAL_CVS" ]; then
    echo "ERROR: local CV folder not found at $LOCAL_CVS"
    echo "Set CV_BASE_DIR_LOCAL=<path-to-cvbz> and re-run."
    exit 1
fi
rm -rf ./cvs
mkdir -p ./cvs
cp "$LOCAL_CVS"/*.tex ./cvs/
echo "  staged $(ls ./cvs | wc -l) .tex files"

echo
echo "==> Build + push image via Cloud Build (no local Docker needed)"
gcloud builds submit --tag "$IMAGE" --project "$PROJECT_ID" .
rm -rf ./cvs   # leave a clean working tree afterwards

echo
echo "==> Compose env vars for the job"
ENV_VARS="OPENROUTER_API_KEY=${OPENROUTER_API_KEY:?},DATABASE_URL=${DATABASE_URL:?}"
[ -n "${TELEGRAM_BOT_TOKEN:-}" ]         && ENV_VARS="$ENV_VARS,TELEGRAM_BOT_TOKEN=$TELEGRAM_BOT_TOKEN"
[ -n "${TELEGRAM_CHAT_ID:-}" ]           && ENV_VARS="$ENV_VARS,TELEGRAM_CHAT_ID=$TELEGRAM_CHAT_ID"
[ -n "${GMAIL_ADDRESS:-}" ]              && ENV_VARS="$ENV_VARS,GMAIL_ADDRESS=$GMAIL_ADDRESS"
[ -n "${GMAIL_OAUTH_CLIENT_ID:-}" ]      && ENV_VARS="$ENV_VARS,GMAIL_OAUTH_CLIENT_ID=$GMAIL_OAUTH_CLIENT_ID"
[ -n "${GMAIL_OAUTH_CLIENT_SECRET:-}" ]  && ENV_VARS="$ENV_VARS,GMAIL_OAUTH_CLIENT_SECRET=$GMAIL_OAUTH_CLIENT_SECRET"
[ -n "${ADAPTATION_MODE:-}" ]            && ENV_VARS="$ENV_VARS,ADAPTATION_MODE=$ADAPTATION_MODE"
[ -n "${DISCOVER_INTERVAL_HOURS:-}" ]    && ENV_VARS="$ENV_VARS,DISCOVER_INTERVAL_HOURS=$DISCOVER_INTERVAL_HOURS"

echo
echo "==> Deploy/Update Cloud Run Job"
if gcloud run jobs describe "$JOB_NAME" --region "$REGION" --project "$PROJECT_ID" >/dev/null 2>&1; then
    gcloud run jobs update "$JOB_NAME" \
        --image "$IMAGE" --region "$REGION" --project "$PROJECT_ID" \
        --max-retries 1 --task-timeout 30m --memory 1Gi --cpu 1 \
        --set-env-vars "$ENV_VARS"
else
    gcloud run jobs create "$JOB_NAME" \
        --image "$IMAGE" --region "$REGION" --project "$PROJECT_ID" \
        --max-retries 1 --task-timeout 30m --memory 1Gi --cpu 1 \
        --set-env-vars "$ENV_VARS"
fi

echo
echo "==> Ensure scheduler service account exists and can invoke the job"
SA="auto-pfe-scheduler@$PROJECT_ID.iam.gserviceaccount.com"
gcloud iam service-accounts describe "$SA" --project "$PROJECT_ID" >/dev/null 2>&1 \
    || gcloud iam service-accounts create auto-pfe-scheduler \
        --display-name "auto-pfe scheduler" --project "$PROJECT_ID"
gcloud projects add-iam-policy-binding "$PROJECT_ID" \
    --member "serviceAccount:$SA" --role roles/run.invoker --quiet >/dev/null

echo
echo "==> Create/Update Cloud Scheduler entry"
SCHED_NAME="${JOB_NAME}-trigger"
JOB_URI="https://$REGION-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/$PROJECT_ID/jobs/$JOB_NAME:run"

if gcloud scheduler jobs describe "$SCHED_NAME" --location "$REGION" --project "$PROJECT_ID" >/dev/null 2>&1; then
    gcloud scheduler jobs update http "$SCHED_NAME" \
        --location "$REGION" --project "$PROJECT_ID" \
        --schedule "$SCHEDULE" --time-zone "Africa/Casablanca" \
        --uri "$JOB_URI" --http-method POST \
        --oauth-service-account-email "$SA"
else
    gcloud scheduler jobs create http "$SCHED_NAME" \
        --location "$REGION" --project "$PROJECT_ID" \
        --schedule "$SCHEDULE" --time-zone "Africa/Casablanca" \
        --uri "$JOB_URI" --http-method POST \
        --oauth-service-account-email "$SA"
fi

echo
echo "==> DONE."
echo "Trigger a one-off run with:"
echo "    gcloud run jobs execute $JOB_NAME --region $REGION --project $PROJECT_ID"
echo "Tail logs with:"
echo "    gcloud beta run jobs logs tail $JOB_NAME --region $REGION --project $PROJECT_ID"
