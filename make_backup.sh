#!/bin/bash

# ==============================================================================
# GIGACHAD ARCHIVE BACKUP SCRIPT (EXPLICIT DIRECTORY & DROPBOX VAULT PASS)
# ==============================================================================

PROJECT_NAME="the_slim_fatty_prod"
TARGET_DIR="$HOME/Library/CloudStorage/Dropbox/the_slim_fatty_backups"

# Move to the directory where this script actually lives
cd "$(dirname "$0")" || exit 1

mkdir -p "$TARGET_DIR"

TIMESTAMP=$(date +"%Y-%m-%d_%H%M%S")
ZIP_FILENAME="the_slim_fatty_snapshot_${TIMESTAMP}.zip"
FULL_OUT_PATH="$TARGET_DIR/$ZIP_FILENAME"

echo "========================================="
echo "🚀 Initializing Gigachad Archive Dropbox Backup"
echo "📦 Target Cloud Path: $FULL_OUT_PATH"
echo "========================================="

# 1. First, add the empty images directory explicitly to the zip file
if [ -d "images" ]; then
    zip -q "$FULL_OUT_PATH" images/
fi

# 2. Next, add everything else while ignoring the heavy asset and binary files
zip -r "$FULL_OUT_PATH" . \
    -x ".venv*/*" \
    -x "venv*/*" \
    -x ".git/*" \
    -x "images/*" \
    -x "db.sqlite3" \
    -x "**/__pycache__/*" \
    -x "**/*.pyc" \
    -x ".pytest_cache/*" \
    -x "staticfiles/*" \
    -x "*.DS_Store" \
    -x ".elasticbeanstalk/app_versions/*" \
    -x "tailwindcss" \
    -x "make_backup.sh"

if [ $? -eq 0 ]; then
    echo "========================================="
    echo "✅☁️ SUCCESS: Clean snapshot generated safely!"
    echo "⚡ File Size: $(du -sh "$FULL_OUT_PATH" | cut -f1)"
    echo "========================================="
else
    echo "❌ ERROR: Backup execution failed."
    exit 1
fi
