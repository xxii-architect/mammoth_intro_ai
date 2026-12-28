#!/usr/bin/env bash
# MammothOS Deploy Script for DigitalOcean Droplet
# This script is executed by GitHub Actions deploy workflow after SSH into the droplet.
#
# Usage:
#   bash /opt/mammothos/mammoth_intro_ai/scripts/deploy-droplet.sh
#
# Expected environment:
#   - Working directory: /opt/mammothos/mammoth_intro_ai
#   - User has sudo access for systemctl and file operations
#   - Backend service: mammothos (systemd unit)
#   - Frontend output: /var/www/mammothos-ui

set -euo pipefail

APP_ROOT="/opt/mammothos/mammoth_intro_ai"
UI_BUILD_DIR="${APP_ROOT}/ui/mad-architecht-command-center/dist"
UI_DEPLOY_DIR="/var/www/mammothos-ui"
BACKEND_SERVICE="mammothos"
NGINX_SERVICE="nginx"

echo "=========================================="
echo "MammothOS Deploy: Starting"
echo "=========================================="

cd "$APP_ROOT"

# Step 1: Pull latest main
echo ""
echo "[1/6] Pulling latest main branch..."
git fetch origin
git checkout main
git pull --ff-only origin main

# Step 2: Build frontend
echo ""
echo "[2/6] Building frontend..."
cd "${APP_ROOT}/ui/mad-architecht-command-center"

# Guard: .env.production must exist before build or Supabase vars will be empty
if [ ! -f ".env.production" ]; then
  echo ""
  echo "✗ ERROR: .env.production is missing from the UI directory."
  echo "  This file is NOT tracked in git (intentionally) and must be created"
  echo "  manually on the server. Run from local machine:"
  echo ""
  echo "    scp ui/mad-architecht-command-center/.env.production \\"
  echo "        root@${DO_HOST:-165.227.80.86}:/opt/mammothos/mammoth_intro_ai/ui/mad-architecht-command-center/.env.production"
  echo ""
  exit 1
fi

npm install --prefer-offline --no-audit
node --input-type=module -e '
  import { loadEnv } from "vite";
  import { resolveSupabasePublicKey } from "./src/lib/supabaseConfig.js";
  const env = { ...loadEnv("production", process.cwd(), "VITE_"), ...process.env };
  if (env.VITE_SUPABASE_SECRET_KEY || env.VITE_SUPABASE_SERVICE_ROLE_KEY) throw new Error("Supabase secret keys must not be configured in the frontend.");
  const key = resolveSupabasePublicKey(env.VITE_SUPABASE_PUBLISHABLE_KEY, env.VITE_SUPABASE_ANON_KEY);
  if (!env.VITE_SUPABASE_URL || !key) throw new Error("Missing production Supabase configuration; refusing to publish.");
  if (!["https:", "http:"].includes(new URL(env.VITE_SUPABASE_URL).protocol)) throw new Error("Invalid production Supabase URL; refusing to publish.");
'
npm run build

# Step 3: Deploy frontend
echo ""
echo "[3/6] Deploying frontend to ${UI_DEPLOY_DIR}..."
sudo mkdir -p "$UI_DEPLOY_DIR"
# Keep hashed assets for tabs that loaded the previous release. Publish HTML last.
sudo cp -r "${UI_BUILD_DIR}/assets" "$UI_DEPLOY_DIR/"
for item in "${UI_BUILD_DIR}/"*; do
  [ "$(basename "$item")" = "assets" ] && continue
  [ "$(basename "$item")" = "index.html" ] && continue
  sudo cp -r "$item" "$UI_DEPLOY_DIR/"
done
sudo install -m 644 "${UI_BUILD_DIR}/index.html" "${UI_DEPLOY_DIR}/index.html.next"
sudo mv "${UI_DEPLOY_DIR}/index.html.next" "${UI_DEPLOY_DIR}/index.html"
echo "✓ Frontend deployed"

# Step 4: Restart backend
echo ""
echo "[4/6] Restarting backend service '${BACKEND_SERVICE}'..."
cd "$APP_ROOT"
BACKEND_PID="$(sudo systemctl show "$BACKEND_SERVICE" --property=MainPID --value)"
if [ -z "${MAMMOTH_PYTHON:-}" ]; then
  if [ "$BACKEND_PID" = "0" ]; then
    echo "Backend is not running. Set MAMMOTH_PYTHON to its Python environment."
    exit 1
  fi
  BACKEND_EXECUTABLE="$(sudo cat "/proc/${BACKEND_PID}/cmdline" | tr '\0' '\n' | head -n 1)"
  case "$(basename "$BACKEND_EXECUTABLE")" in
    python*) MAMMOTH_PYTHON="$BACKEND_EXECUTABLE" ;;
    uvicorn|gunicorn) MAMMOTH_PYTHON="$(dirname "$BACKEND_EXECUTABLE")/python" ;;
    *) echo "Cannot identify backend Python. Set MAMMOTH_PYTHON explicitly."; exit 1 ;;
  esac
fi
if [ ! -x "$MAMMOTH_PYTHON" ]; then
  echo "Backend Python is not executable: ${MAMMOTH_PYTHON}"
  exit 1
fi
echo "Installing backend dependencies in its existing Python environment..."
"$MAMMOTH_PYTHON" -m pip install -r requirements.txt
echo "Configuring Mammoth-only document upload proxy limits..."
UPLOAD_MAX_BYTES="$("$MAMMOTH_PYTHON" -c "import sys; sys.path.insert(0, 'src'); from dotenv import load_dotenv; load_dotenv('.env', override=False); from mammoth_os.documents import capabilities; print(capabilities()['max_file_bytes'])")"
PROXY_ARGS=(--ui-root "$UI_DEPLOY_DIR" --max-bytes "$UPLOAD_MAX_BYTES")
if [ -n "${MAMMOTH_NGINX_SITE:-}" ]; then
  PROXY_ARGS+=(--site "$MAMMOTH_NGINX_SITE")
fi
sudo "$MAMMOTH_PYTHON" scripts/configure_upload_proxy.py "${PROXY_ARGS[@]}"
sudo systemctl restart "$BACKEND_SERVICE"
sleep 2
if sudo systemctl is-active --quiet "$BACKEND_SERVICE"; then
  echo "✓ Backend restarted and running"
else
  echo "✗ Backend failed to start. Run: sudo systemctl status ${BACKEND_SERVICE}"
  exit 1
fi

# Step 5: Reload nginx
echo ""
echo "[5/6] Testing nginx config..."
sudo nginx -t
echo ""
echo "[6/6] Reloading nginx..."
sudo systemctl reload "$NGINX_SERVICE"
sleep 1
if sudo systemctl is-active --quiet "$NGINX_SERVICE"; then
  echo "✓ Nginx reloaded and running"
else
  echo "✗ Nginx failed. Run: sudo systemctl status ${NGINX_SERVICE}"
  exit 1
fi

echo ""
echo "=========================================="
echo "✓ Deploy complete!"
echo "=========================================="
echo ""
echo "Frontend: ${UI_DEPLOY_DIR}"
echo "Backend:  ${BACKEND_SERVICE} (systemd)"
echo "Nginx:    ${NGINX_SERVICE} (systemd)"
echo ""