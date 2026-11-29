#!/bin/bash
# Demo backend for the promo video's screenshots: this checkout's source, a temporary state directory,
# no cloud, no real mail. The duck kit and the robot model packages are the ones under .build
# (scripts/build_macos.py makes them). PY chooses the Python (it needs the app's requirements and mujoco).
R=$(cd "$(dirname "$0")/../.." && pwd -P)
PY=${PY:-python3}
STATE=${PROMO_DEMO_STATE:-$(mktemp -d -t nx-promo-demo)}
cd "$R" || exit 2
export PYTHONPATH="$R/spec:$R/runtime:$R/sdk:$R:$R/tests" PYTHONDONTWRITEBYTECODE=1
export NEUXMIND_MAIL_DEV_ECHO=1 NEUXMIND_CLOUD_AUTO_LOGIN=0 NEUXMIND_DEFAULT_CLOUD_URL=http://127.0.0.1:9
export NEUXMIND_DUCK_KIT_DIR="$R/.build/duck-kit" NEUXMIND_ROBOT_MODELS_DIR="$R/.build/robot-models"
export NEUXMIND_DUCK_DASHBOARD=http://127.0.0.1:9
unset SSH_AUTH_SOCK NEUXMIND_SMTP_HOST NEUXMIND_SMTP_USER NEUXMIND_SMTP_PASSWORD
exec "$PY" -m brainos.server --port "${PROMO_DEMO_PORT:-18811}" --state-dir "$STATE"
