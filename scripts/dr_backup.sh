#!/bin/bash
set -e

# Disaster Recovery: Backup Script
# This script performs a full logical backup of the PostgreSQL database.

DB_HOST=${DB_HOST:-"localhost"}
DB_PORT=${DB_PORT:-"5432"}
DB_USER=${DB_USER:-"perpetua"}
DB_NAME=${DB_NAME:-"perpetua"}
export PGPASSWORD=${DB_PASSWORD:-"perpetua"}

BACKUP_DIR="backups"
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
BACKUP_FILE="${BACKUP_DIR}/perpetua_db_${TIMESTAMP}.sql"

mkdir -p $BACKUP_DIR

echo "Starting backup of ${DB_NAME} at ${DB_HOST}:${DB_PORT}..."
pg_dump -h $DB_HOST -p $DB_PORT -U $DB_USER -d $DB_NAME -F c -f $BACKUP_FILE

echo "Backup completed successfully: ${BACKUP_FILE}"
ls -lh $BACKUP_FILE
