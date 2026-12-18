#!/usr/bin/env bash
# Deploy the FastAPI app to Vercel as its own project. The repo-root vercel.json belongs to the
# web app, so the API ships from a staging dir (code + requirements only; no tests, data or web).
# Usage: scripts/deploy_api.sh [--prod]
set -euo pipefail
cd "$(dirname "$0")/.."
rm -rf .deploy/api && mkdir -p .deploy/api
cp -R app scoring requirements.txt .deploy/api/
find .deploy/api -name __pycache__ -prune -exec rm -rf {} +
cd .deploy/api
echo '{"$schema":"https://openapi.vercel.sh/vercel.json"}' > vercel.json
vercel deploy --yes --name autoagent-api "$@"
