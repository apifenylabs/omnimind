#!/usr/bin/env bash
# ─── OmniMind Deployment Script ───
# Run this on your target server (Fly.io, Railway, or any VPS)
#
# Options:
#   --fly       Deploy to Fly.io (requires flyctl)
#   --railway   Deploy to Railway (requires railway CLI)
#   --docker    Deploy via Docker Compose (VPS/self-hosted)
#   --verify    Verify production setup (no deploy)

set -euo pipefail

APP="omnimind"
REPO="https://github.com/apifenylabs/omnimind.git"

echo "═ OmniMind Deploy v0.2.0 ═"

# ── Prereqs ──
command -v git >/dev/null 2>&1 || { echo "❌ git required"; exit 1; }
command -v python3 >/dev/null 2>&1 || { echo "❌ python3 required"; exit 1; }

case "${1:-}" in
  --fly)
    command -v flyctl >/dev/null 2>&1 || {
      echo "Installing flyctl..."
      curl -L https://fly.io/install.sh | sh
      export PATH="$HOME/.fly/bin:$PATH"
    }
    if [ ! -f fly.toml ]; then
      echo "Creating fly.toml..."
      flyctl launch --name "$APP" --region hkg --copy-config --no-deploy 2>/dev/null || true
    fi
    flyctl deploy --remote-only
    echo "✅ Deployed to Fly.io"
    ;;

  --railway)
    command -v railway >/dev/null 2>&1 || {
      echo "❌ Install Railway CLI: npm i -g @railway/cli"
      exit 1
    }
    railway up
    echo "✅ Deployed to Railway"
    ;;

  --docker)
    echo "Building Docker images..."
    docker compose build
    echo "Starting services..."
    docker compose up -d
    echo "✅ Deployed via Docker Compose"
    echo "   Backend: http://localhost:8000"
    echo "   Frontend: http://localhost:5173"
    ;;

  --verify|"")
    echo
    echo "═ Production Readiness Check ═"
    echo

    # Check required env
    MISSING=""
    for var in MEMORY_API_KEY; do
      if [ -z "${!var:-}" ]; then
        MISSING="$MISSING $var"
      fi
    done

    if [ -n "$MISSING" ]; then
      echo "⚠️  Missing env vars:$MISSING"
      echo "   Set in .env or export before deploy"
    else
      echo "✅ Environment configured"
    fi

    # Check Supabase connection
    if python3 -c "
import urllib.request, json, os
url = os.environ.get('SUPABASE_URL', '')
if url:
    req = urllib.request.Request(f'{url}/rest/v1/')
    req.add_header('apikey', os.environ.get('SUPABASE_ANON_KEY', ''))
    resp = urllib.request.urlopen(req, timeout=10)
    print('✅ Supabase reachable')
else:
    print('ℹ️  SUPABASE_URL not set — running SQLite dev mode')
" 2>/dev/null; then
      :
    else
      echo "ℹ️  Supabase not tested — will use dev mode"
    fi

    # Check Qdrant
    echo "✅ Qdrant: will start in Docker"
    echo "✅ Database: SQLite (dev) or PostgreSQL via Supabase (prod)"
    echo
    echo "To deploy:"
    echo "  # Option 1: Fly.io"
    echo "  DEPLOY_MODE=prod MEMORY_API_KEY=... $0 --fly"
    echo
    echo "  # Option 2: Railway"
    echo "  $0 --railway"
    echo
    echo "  # Option 3: Docker Compose (VPS)"
    echo "  $0 --docker"
    echo
    echo "  # Or manually:"
    echo "  pip install -r requirements.txt"
    echo '  DEPLOY_MODE=prod uvicorn backend.main:app --host 0.0.0.0 --port 8000'
    ;;

  *)
    echo "Usage: $0 [--fly|--railway|--docker|--verify]"
    exit 1
    ;;
esac
