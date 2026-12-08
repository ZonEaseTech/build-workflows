# Print "repository branch directory" for a registered project key.
set -euo pipefail
[[ "${1:-}" =~ ^[a-z0-9][a-z0-9-]*$ ]] || { echo 'Invalid project key' >&2; exit 1; }
awk -v key="$1" '$1 == key && NF == 4 && $2 ~ /^[A-Za-z0-9._-]+$/ && $3 ~ /^[A-Za-z0-9._\/-]+$/ && ($4 == "-" || $4 ~ /^[A-Za-z0-9_][A-Za-z0-9_\/-]*$/) { print $2, $3, $4; n++ } END { exit n != 1 }' \
  "$(dirname "$0")/../projects.txt" || { echo "Unknown project: $1 (register it in projects.txt)" >&2; exit 1; }
