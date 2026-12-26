#!/usr/bin/env bash
set -euo pipefail

# Snapshot exo-prime etcd via the kube-system etcd static pod, compress with gzip,
# stream over SSH to trunks, and retain the most recent 14 snapshots.

REMOTE_USER="${BACKUP_REMOTE_USER:-jorge}"
REMOTE_HOST="${BACKUP_REMOTE_HOST:-192.168.1.101}"
REMOTE_DIR="${BACKUP_REMOTE_DIR:-/storage/backups/exo-prime-gen2}"
SSH_KEY="${BACKUP_SSH_KEY:-/root/.ssh/id_backup_trunks}"
KEEP_COUNT="${BACKUP_KEEP_COUNT:-14}"
KUBECONFIG_PATH="${KUBECONFIG:-/etc/kubernetes/admin.conf}"
ETCD_POD="${BACKUP_ETCD_POD:-etcd-exo-prime}"

TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
SNAP_NAME="etcd-exo-prime-${TIMESTAMP}.db"
HOST_SNAP="/var/lib/etcd/.${SNAP_NAME}"
REMOTE_FILE="${REMOTE_DIR}/${SNAP_NAME}.gz"
REMOTE_TMP="${REMOTE_FILE}.part"

cleanup() {
  rm -f "${HOST_SNAP}"
}
trap cleanup EXIT

SSH_OPTS=(
  -i "${SSH_KEY}"
  -o BatchMode=yes
  -o StrictHostKeyChecking=accept-new
  -o ConnectTimeout=15
)

/usr/bin/kubectl --kubeconfig="${KUBECONFIG_PATH}" -n kube-system exec "${ETCD_POD}" -- \
  etcdctl \
    --endpoints=https://127.0.0.1:2379 \
    --cacert=/etc/kubernetes/pki/etcd/ca.crt \
    --cert=/etc/kubernetes/pki/etcd/server.crt \
    --key=/etc/kubernetes/pki/etcd/server.key \
    snapshot save "/var/lib/etcd/.${SNAP_NAME}"

if [[ ! -s "${HOST_SNAP}" ]]; then
  echo "error: etcd snapshot ${HOST_SNAP} is missing or empty" >&2
  exit 1
fi

# shellcheck disable=SC2029 # Intentional client-side expansion of backup target paths
ssh "${SSH_OPTS[@]}" "${REMOTE_USER}@${REMOTE_HOST}" \
  "mkdir -p '${REMOTE_DIR}' && umask 077 && cat > '${REMOTE_TMP}' && mv '${REMOTE_TMP}' '${REMOTE_FILE}' && ls -1t '${REMOTE_DIR}'/etcd-exo-prime-*.db.gz | tail -n +$((KEEP_COUNT + 1)) | xargs -r rm -f" \
  < <(gzip -c "${HOST_SNAP}")

echo "backup complete: ${REMOTE_USER}@${REMOTE_HOST}:${REMOTE_FILE}"
