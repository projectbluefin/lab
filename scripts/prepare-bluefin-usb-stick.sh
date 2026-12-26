#!/usr/bin/env bash
set -euo pipefail

# Prepare a Bluefin Server USB installer stick for unattended node provisioning.
# Hard safety gates refuse any non-USB target or overlapping OS/USB disks.

IMAGE=""
RELEASE=""
USB_DEV=""
TARGET_OS_DISK=""
BUTANE_FILE=""
PASSPHRASE_FILE=""
KEY_MODE="auto"   # auto | tpm2 | null-key
SET_BOOTNEXT=0
DRY_RUN=0
SELF_TEST=0

usage() {
  cat <<'EOF'
Usage: prepare-bluefin-usb-stick.sh [options]

Options:
  --image <installer.raw>       Local raw installer image to flash
  --release <tag>               Download release image + SHA256SUMS + GPG sig
  --usb </dev/sdX>              Target USB block device (must have TRAN=usb)
  --target-os-disk <by-id>      Target OS NVMe disk (/dev/disk/by-id/...)
  --butane <file.bu>            Butane config to install as homelab-node.bu
  --passphrase-file <file>      Cluster passphrase file to seal with systemd-creds
  --tpm2                        Seal credentials with TPM2 (default if /dev/tpmrm0 exists)
  --null-key                    Explicitly opt in to null-key credential sealing
  --set-bootnext                Set UEFI BootNext via efibootmgr to the USB entry
  --dry-run                     Validate inputs and print planned actions only
  --self-test                   Run internal safety-gate and config generation tests
  -h, --help                    Show this help
EOF
}

die() {
  echo "error: $*" >&2
  exit 1
}

log() {
  echo "[prepare-usb] $*"
}

resolve_key_mode() {
  local requested="$1"
  local tpm_path="${TPM_DEVICE_PATH:-/dev/tpmrm0}"
  case "$requested" in
    tpm2)
      [[ -e "$tpm_path" ]] || die "--tpm2 requested but ${tpm_path} does not exist"
      echo "tpm2"
      ;;
    null-key)
      echo "null-key"
      ;;
    auto)
      if [[ -e "$tpm_path" ]]; then
        echo "tpm2"
      else
        die "no TPM2 device at ${tpm_path}; re-run with explicit --null-key to opt in"
      fi
      ;;
    *)
      die "unknown key mode: $requested"
      ;;
  esac
}

validate_usb_device() {
  local dev="$1"
  local tran=""
  if [[ -n "${MOCK_LSBLK_TRAN:-}" ]]; then
    tran="${MOCK_LSBLK_TRAN}"
  else
    [[ -b "$dev" ]] || die "USB target '$dev' is not a block device"
    tran="$(lsblk -ndo TRAN "$dev" 2>/dev/null | tr -d '[:space:]')"
  fi
  [[ "$tran" == "usb" ]] || die "refusing to touch '$dev': TRAN='${tran:-unknown}' (must be 'usb')"
}

validate_target_os_disk() {
  local usb="$1"
  local os_disk="$2"
  local usb_real os_real

  [[ -n "$os_disk" ]] || die "--target-os-disk is required"

  if [[ -n "${MOCK_OS_DISK_REAL:-}" ]]; then
    usb_real="${MOCK_USB_DISK_REAL:-$usb}"
    os_real="${MOCK_OS_DISK_REAL}"
  else
    [[ -b "$os_disk" ]] || die "--target-os-disk '$os_disk' is not a valid block device"
    usb_real="$(readlink -f "$usb")"
    os_real="$(readlink -f "$os_disk")"
  fi

  [[ "$os_real" != "$usb_real" ]] || die "refusing: --target-os-disk ('$os_disk') resolves to the same device as --usb ('$usb')"
}

render_loader_conf() {
  cat <<'EOF'
default bluefin-server-installer_*@homelab-node
timeout 5
editor no
EOF
}

render_sysinstall_dropin() {
  local target_disk="$1"
  cat <<EOF
[Service]
ExecStart=
ExecStart=/usr/lib/systemd/systemd-sysinstall --confirm=no ${target_disk}
EOF
}

seal_credential() {
  local mode="$1"
  local name="$2"
  local src="$3"
  local dst="$4"
  if [[ "$mode" == "tpm2" ]]; then
    systemd-creds encrypt --with-key=tpm2 --name="$name" "$src" "$dst"
  else
    systemd-creds encrypt --with-key=null --name="$name" "$src" "$dst"
  fi
}

verify_release_checksums() {
  local dir="$1"
  local image_name="$2"
  [[ -f "${dir}/SHA256SUMS" ]] || die "missing SHA256SUMS in ${dir}"
  [[ -f "${dir}/SHA256SUMS.asc" || -f "${dir}/SHA256SUMS.sig" ]] || die "missing GPG signature for SHA256SUMS in ${dir}"

  if [[ -f "${dir}/SHA256SUMS.asc" ]]; then
    gpg --verify "${dir}/SHA256SUMS.asc" "${dir}/SHA256SUMS" || die "GPG verification failed for SHA256SUMS.asc"
  else
    gpg --verify "${dir}/SHA256SUMS.sig" "${dir}/SHA256SUMS" || die "GPG verification failed for SHA256SUMS.sig"
  fi

  (
    cd "$dir"
    grep -F "  ${image_name}" SHA256SUMS | sha256sum -c -
  ) || die "SHA256 checksum verification failed for ${image_name}"
}

download_release() {
  local tag="$1"
  local dest="$2"
  local base_url="${BLUEFIN_RELEASE_BASE_URL:-https://github.com/projectbluefin/server/releases/download/${tag}}"
  local img_name="bluefin-server-installer-${tag}.raw"

  command -v curl >/dev/null || die "curl is required for --release"
  command -v gpg >/dev/null || die "gpg is required for --release signature verification"

  log "downloading release ${tag} from ${base_url}"
  curl -fsSL -o "${dest}/${img_name}" "${base_url}/${img_name}"
  curl -fsSL -o "${dest}/SHA256SUMS" "${base_url}/SHA256SUMS"
  if curl -fsSL -o "${dest}/SHA256SUMS.asc" "${base_url}/SHA256SUMS.asc"; then
    :
  else
    curl -fsSL -o "${dest}/SHA256SUMS.sig" "${base_url}/SHA256SUMS.sig"
  fi

  verify_release_checksums "$dest" "$img_name"
  IMAGE="${dest}/${img_name}"
}

run_self_test() {
  log "running self-test suite..."

  # 1. Refuse non-USB device (e.g., NVMe)
  if MOCK_LSBLK_TRAN=nvme bash -c "$(declare -f die validate_usb_device); validate_usb_device /dev/nvme0n1" 2>/dev/null; then
    die "self-test failed: non-USB NVMe device was accepted"
  fi
  log "PASS: refuses TRAN=nvme"

  # 2. Accept USB device
  MOCK_LSBLK_TRAN=usb validate_usb_device /dev/sda
  log "PASS: accepts TRAN=usb"

  # 3. Refuse identical USB and OS target disk
  if MOCK_USB_DISK_REAL=/dev/sda MOCK_OS_DISK_REAL=/dev/sda bash -c "$(declare -f die validate_target_os_disk); validate_target_os_disk /dev/sda /dev/disk/by-id/mock-usb" 2>/dev/null; then
    die "self-test failed: overlapping USB and target OS disk was accepted"
  fi
  log "PASS: refuses overlapping USB and OS disk"

  # 4. Accept distinct target OS disk
  MOCK_USB_DISK_REAL=/dev/sda MOCK_OS_DISK_REAL=/dev/nvme0n1 validate_target_os_disk /dev/sda /dev/disk/by-id/nvme-mock
  log "PASS: accepts distinct target OS disk"

  # 5. Refuse auto key mode without TPM2
  if TPM_DEVICE_PATH=/nonexistent/tpmrm0 bash -c "$(declare -f die resolve_key_mode); resolve_key_mode auto" 2>/dev/null; then
    die "self-test failed: auto key mode silently fell back without TPM2"
  fi
  log "PASS: requires explicit --null-key when TPM2 absent"

  # 6. Allow explicit --null-key
  [[ "$(TPM_DEVICE_PATH=/nonexistent/tpmrm0 resolve_key_mode null-key)" == "null-key" ]] || die "self-test failed: --null-key rejected"
  log "PASS: allows explicit --null-key"

  # 7. Verify loader.conf rendering
  local loader_out
  loader_out="$(render_loader_conf)"
  grep -q '^default bluefin-server-installer_\*@homelab-node$' <<<"$loader_out" || die "self-test failed: bad loader.conf"
  log "PASS: generated loader.conf matches contract"

  # 8. Verify sysinstall drop-in rendering
  local dropin_out
  dropin_out="$(render_sysinstall_dropin /dev/disk/by-id/nvme-Micron_2450_MTFDKBA1T0TFK_214632E64A2A)"
  grep -q -- '--confirm=no /dev/disk/by-id/nvme-Micron_2450_MTFDKBA1T0TFK_214632E64A2A' <<<"$dropin_out" || die "self-test failed: bad sysinstall drop-in"
  log "PASS: generated sysinstall drop-in matches contract"

  log "all self-tests passed"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --image) IMAGE="$2"; shift 2 ;;
    --release) RELEASE="$2"; shift 2 ;;
    --usb) USB_DEV="$2"; shift 2 ;;
    --target-os-disk) TARGET_OS_DISK="$2"; shift 2 ;;
    --butane) BUTANE_FILE="$2"; shift 2 ;;
    --passphrase-file) PASSPHRASE_FILE="$2"; shift 2 ;;
    --tpm2) KEY_MODE="tpm2"; shift ;;
    --null-key) KEY_MODE="null-key"; shift ;;
    --set-bootnext) SET_BOOTNEXT=1; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    --self-test) SELF_TEST=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown argument: $1" ;;
  esac
done

if [[ "$SELF_TEST" -eq 1 ]]; then
  run_self_test
  exit 0
fi

[[ -n "$USB_DEV" ]] || die "--usb is required"
[[ -n "$TARGET_OS_DISK" ]] || die "--target-os-disk is required"
[[ -n "$BUTANE_FILE" ]] || die "--butane is required"
[[ -f "$BUTANE_FILE" ]] || die "--butane file not found: $BUTANE_FILE"
[[ -n "$PASSPHRASE_FILE" ]] || die "--passphrase-file is required"
[[ -f "$PASSPHRASE_FILE" ]] || die "--passphrase-file not found: $PASSPHRASE_FILE"
if [[ -n "$IMAGE" && -n "$RELEASE" ]]; then
  die "specify only one of --image or --release"
fi
if [[ -z "$IMAGE" && -z "$RELEASE" ]]; then
  die "one of --image or --release is required"
fi
if [[ -n "$IMAGE" && ! -f "$IMAGE" ]]; then
  die "--image file not found: $IMAGE"
fi

RESOLVED_KEY_MODE="$(resolve_key_mode "$KEY_MODE")"

if [[ "$DRY_RUN" -eq 1 ]]; then
  if [[ -b "$USB_DEV" ]]; then
    validate_usb_device "$USB_DEV"
  fi
  if [[ -b "$USB_DEV" && -b "$TARGET_OS_DISK" ]]; then
    validate_target_os_disk "$USB_DEV" "$TARGET_OS_DISK"
  fi
  log "DRY-RUN: usb=${USB_DEV} target_os_disk=${TARGET_OS_DISK} butane=${BUTANE_FILE} key_mode=${RESOLVED_KEY_MODE} set_bootnext=${SET_BOOTNEXT}"
  log "DRY-RUN: /loader/loader.conf:"
  render_loader_conf
  log "DRY-RUN: sysinstall drop-in:"
  render_sysinstall_dropin "$TARGET_OS_DISK"
  exit 0
fi

# Hard safety gates before any destructive action
validate_usb_device "$USB_DEV"
validate_target_os_disk "$USB_DEV" "$TARGET_OS_DISK"

TMPDIR="$(mktemp -d)"
MOUNT_DIR="${TMPDIR}/esp"
cleanup() {
  if mountpoint -q "$MOUNT_DIR" 2>/dev/null; then
    umount "$MOUNT_DIR" || true
  fi
  rm -rf "$TMPDIR"
}
trap cleanup EXIT

if [[ -n "$RELEASE" ]]; then
  download_release "$RELEASE" "$TMPDIR"
fi

log "flashing ${IMAGE} -> ${USB_DEV}"
dd if="$IMAGE" of="$USB_DEV" bs=4M status=progress conv=fsync
partprobe "$USB_DEV" || true
udevadm settle || true

ESP_PART="$(lsblk -nro PATH,PARTTYPE "$USB_DEV" | awk 'tolower($2)=="c12a7328-f81f-11d2-ba4b-00a0c93ec93b"{print $1; exit}')"
if [[ -z "$ESP_PART" ]]; then
  ESP_PART="$(lsblk -nro PATH "$USB_DEV" | sed -n '2p')"
fi
[[ -b "$ESP_PART" ]] || die "could not determine ESP partition on ${USB_DEV}"

mkdir -p "$MOUNT_DIR"
mount "$ESP_PART" "$MOUNT_DIR"

log "writing /loader/loader.conf and /bluefin/homelab/homelab-node.bu"
mkdir -p "${MOUNT_DIR}/loader/credentials" "${MOUNT_DIR}/bluefin/homelab"
render_loader_conf > "${MOUNT_DIR}/loader/loader.conf"
cp "$BUTANE_FILE" "${MOUNT_DIR}/bluefin/homelab/homelab-node.bu"

DROPIN_SRC="${TMPDIR}/systemd-sysinstall.dropin"
render_sysinstall_dropin "$TARGET_OS_DISK" > "$DROPIN_SRC"

log "sealing credentials with key_mode=${RESOLVED_KEY_MODE}"
seal_credential "$RESOLVED_KEY_MODE" \
  "systemd.unit-dropin.systemd-sysinstall.service" \
  "$DROPIN_SRC" \
  "${MOUNT_DIR}/loader/credentials/systemd.unit-dropin.systemd-sysinstall.service.cred"

seal_credential "$RESOLVED_KEY_MODE" \
  "bluefin-cluster.passphrase" \
  "$PASSPHRASE_FILE" \
  "${MOUNT_DIR}/loader/credentials/bluefin-cluster.passphrase.cred"

sync
umount "$MOUNT_DIR"
log "USB installer stick prepared successfully on ${USB_DEV}"

if [[ "$SET_BOOTNEXT" -eq 1 ]]; then
  command -v efibootmgr >/dev/null || die "efibootmgr is required for --set-bootnext"
  BOOT_NUM="$(efibootmgr | awk '/USB|Bluefin/i {gsub(/[^0-9A-Fa-f]/,"",$1); print $1; exit}')"
  [[ -n "$BOOT_NUM" ]] || die "could not locate USB boot entry in efibootmgr"
  efibootmgr -n "$BOOT_NUM"
  log "set UEFI BootNext=${BOOT_NUM}"
fi
