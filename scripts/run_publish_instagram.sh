#!/usr/bin/env bash
set -e

# Extract EB environment JSON cleanly and export via Python
eval $(python3 -c "
import json, shlex, subprocess
raw = subprocess.check_output(['/opt/elasticbeanstalk/bin/get-config', 'environment']).decode('utf-8')
data = json.loads(raw)
for k, v in data.items():
    print(f'export {k}={shlex.quote(v)}')
")

# Activate production virtualenv
source /var/app/venv/*/bin/activate

# Execute from app directory and log output
cd /var/app/current
flock -n -E 0 /tmp/publish_instagram.lock \
    python manage.py publish_next_instagram "$@" >> /var/log/instagram_publish.log 2>&1
