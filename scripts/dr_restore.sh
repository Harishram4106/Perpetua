#!/bin/bash
set -e

# Disaster Recovery: Restore Script
# This script restores a full logical backup to the PostgreSQL database.
# WARNING: This should typically be done on a fresh database to avoid conflicts.

if [ -z "$1" ]; then
    echo "Usage: $0 <backup_file.sql>"
    exit 1
fi

BACKUP_FILE=$1

if [ ! -f "$BACKUP_FILE" ]; then
    echo "Error: Backup file $BACKUP_FILE does not exist."
    exit 1
fi

DB_HOST=${DB_HOST:-"localhost"}
DB_PORT=${DB_PORT:-"5432"}
DB_USER=${DB_USER:-"perpetua"}
DB_NAME=${DB_NAME:-"perpetua"}
export PGPASSWORD=${DB_PASSWORD:-"perpetua"}

echo "WARNING: You are about to restore $BACKUP_FILE into database $DB_NAME at $DB_HOST:$DB_PORT."
echo "This will overwrite existing data. Continuing in 5 seconds..."
sleep 5

echo "Starting restore..."
pg_restore -h $DB_HOST -p $DB_PORT -U $DB_USER -d $DB_NAME -c --if-exists $BACKUP_FILE

echo "Restore completed successfully."
