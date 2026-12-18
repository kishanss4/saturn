#!/usr/bin/env bash
# Keep a week of local dumps, and a copy on Neon that the site can fall back to.
set -euo pipefail

folder=/var/lib/saturn/backups
dump="$folder/saturn-$(date +%F).dump"
pg_dump --format=custom --no-owner --no-acl --schema=public \
  --exclude-table-data='procrastinate_*' --file="$dump.part" saturn
mv "$dump.part" "$dump"
find "$folder" -name 'saturn-*.dump' -mtime +7 -delete

# An empty copy must never replace a good one.
reviews=$(psql -d saturn -tAc "select count(*) from reviews")
[[ $reviews -gt 0 ]] || { echo "There are no reviews here. Neon keeps its last copy."; exit 1; }
pg_restore --clean --if-exists --no-owner --no-acl --single-transaction --dbname="$NEON_URL" "$dump"
echo "Backed up $reviews reviews."
