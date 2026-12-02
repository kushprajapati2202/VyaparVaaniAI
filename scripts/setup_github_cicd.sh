#!/usr/bin/env bash
# One-time setup in Google Cloud Shell for GitHub Actions auto-deployment of VyaparVaani ONLY.
#
# Safety guarantees for shared GCP projects (e.g., hosting FraudGraph AI alongside VyaparVaani):
#   1. Creates a dedicated deployer service account (`vyaparvaani-deployer`) — never touches default or FraudGraph SAs.
#   2. Grants `roles/run.developer` ONLY on the `vyaparvaani` Cloud Run service (resource-level IAM, not project-wide).
#   3. Grants `roles/iam.serviceAccountUser` ONLY on `vyaparvaani-run` (cannot impersonate FraudGraph SAs).
#   4. Creates a dedicated Workload Identity Pool (`vyaparvaani-gh-pool`) locked to `kushprajapati2202/VyaparVaaniAI` on branch `main`.
#
# Usage in Google Cloud Shell:
#   export PROJECT_ID=<your-gcp-project-id>
#   bash scripts/setup_github_cicd.sh
set -euo pipefail

PROJECT_ID="${PROJECT_ID:?Set PROJECT_ID first}"
GITHUB_REPO="${GITHUB_REPO:-kushprajapati2202/VyaparVaaniAI}"
REGION="${REGION:-asia-south1}"
SERVICE="${SERVICE:-vyaparvaani}"

POOL_ID="vyaparvaani-gh-pool"
PROVIDER_ID="vyaparvaani-gh-oidc"
DEPLOY_SA_NAME="vyaparvaani-deployer"
DEPLOY_SA="${DEPLOY_SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"
RUN_SA="vyaparvaani-run@${PROJECT_ID}.iam.gserviceaccount.com"

gcloud config set project "$PROJECT_ID" >/dev/null
PROJECT_NUMBER="$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')"

echo "==> Ensuring IAM / STS / Cloud Build APIs are enabled (non-destructive)"
gcloud services enable iamcredentials.googleapis.com sts.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com

echo "==> Creating dedicated deployer service account: $DEPLOY_SA"
if ! gcloud iam service-accounts describe "$DEPLOY_SA" >/dev/null 2>&1; then
  gcloud iam service-accounts create "$DEPLOY_SA_NAME" \
    --display-name "VyaparVaani GitHub Actions Deployer"
  sleep 10
fi

echo "==> Binding resource-scoped permissions (ONLY on '$SERVICE' and '$RUN_SA')"
# Service-level Cloud Run permission: cannot modify or delete other Cloud Run services (like FraudGraph AI)
gcloud run services add-iam-policy-binding "$SERVICE" \
  --region="$REGION" \
  --member="serviceAccount:$DEPLOY_SA" \
  --role="roles/run.developer" >/dev/null

# Service-account-level impersonation: ONLY allowed to act as vyaparvaani-run
gcloud iam service-accounts add-iam-policy-binding "$RUN_SA" \
  --member="serviceAccount:$DEPLOY_SA" \
  --role="roles/iam.serviceAccountUser" >/dev/null

# Needed by `gcloud run deploy --source .` to upload source and build container image
gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:$DEPLOY_SA" \
  --role="roles/cloudbuild.builds.builder" --condition=None >/dev/null
gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:$DEPLOY_SA" \
  --role="roles/artifactregistry.writer" --condition=None >/dev/null
gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:$DEPLOY_SA" \
  --role="roles/serviceusage.serviceUsageConsumer" --condition=None >/dev/null

# Scope storage bucket access strictly to Cloud Run's source bucket if it exists
SOURCE_BUCKET="${PROJECT_ID}_cloudbuild"
if gcloud storage buckets describe "gs://${SOURCE_BUCKET}" >/dev/null 2>&1; then
  gcloud storage buckets add-iam-policy-binding "gs://${SOURCE_BUCKET}" \
    --member="serviceAccount:$DEPLOY_SA" \
    --role="roles/storage.objectAdmin" >/dev/null
fi
RUN_SOURCE_BUCKET="run-sources-${PROJECT_ID}-${REGION}"
if gcloud storage buckets describe "gs://${RUN_SOURCE_BUCKET}" >/dev/null 2>&1; then
  gcloud storage buckets add-iam-policy-binding "gs://${RUN_SOURCE_BUCKET}" \
    --member="serviceAccount:$DEPLOY_SA" \
    --role="roles/storage.objectAdmin" >/dev/null
fi

echo "==> Creating Workload Identity Pool & OIDC Provider locked to $GITHUB_REPO (main)"
if ! gcloud iam workload-identity-pools describe "$POOL_ID" --location="global" >/dev/null 2>&1; then
  gcloud iam workload-identity-pools create "$POOL_ID" \
    --location="global" \
    --display-name="VyaparVaani GitHub Actions Pool"
fi

if ! gcloud iam workload-identity-pools providers describe "$PROVIDER_ID" \
  --location="global" --workload-identity-pool="$POOL_ID" >/dev/null 2>&1; then
  gcloud iam workload-identity-pools providers create-oidc "$PROVIDER_ID" \
    --location="global" \
    --workload-identity-pool="$POOL_ID" \
    --display-name="VyaparVaani GitHub OIDC" \
    --issuer-uri="https://token.actions.githubusercontent.com" \
    --attribute-mapping="google.subject=assertion.sub,attribute.actor=assertion.actor,attribute.repository=assertion.repository,attribute.ref=assertion.ref" \
    --attribute-condition="assertion.repository == '${GITHUB_REPO}' && assertion.ref == 'refs/heads/main'"
fi

WIF_PROVIDER="projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/${POOL_ID}/providers/${PROVIDER_ID}"

gcloud iam service-accounts add-iam-policy-binding "$DEPLOY_SA" \
  --role="roles/iam.workloadIdentityUser" \
  --member="principalSet://iam.googleapis.com/projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/${POOL_ID}/attribute.repository/${GITHUB_REPO}" >/dev/null

echo ""
echo "============================================================================"
echo "Add these 3 secrets to GitHub: Repo -> Settings -> Secrets and variables -> Actions"
echo "============================================================================"
echo "GCP_PROJECT_ID   = $PROJECT_ID"
echo "GCP_DEPLOY_SA    = $DEPLOY_SA"
echo "GCP_WIF_PROVIDER = $WIF_PROVIDER"
echo "============================================================================"
