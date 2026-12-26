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
SSH_AUTHORIZED_KEYS_FILE=""
KEY_MODE="auto"   # auto | tpm2 | null-key
KEYRING=""
ALLOW_INSECURE_BOOT=0
CROSS_HOST=0
SET_BOOTNEXT=0
DRY_RUN=0
SELF_TEST=0

usage() {
  cat <<'EOF'
Usage: prepare-bluefin-usb-stick.sh [options]

Options:
  --image <installer.raw>       Local raw installer image to flash
  --release <tag>               Download release image + SHA256SUMS + GPG sig
  --keyring <path>              PGP keyring for gpgv verification (default: /usr/lib/systemd/import-pubring.pgp)
  --usb </dev/sdX>              Target USB block device (must have TRAN=usb)
  --target-os-disk <by-id>      Target OS NVMe disk (/dev/disk/by-id/...)
  --butane <file.bu>            Butane config to install as homelab-node.bu
  --passphrase-file <file>      Cluster passphrase file to seal with systemd-creds
  --ssh-authorized-keys <file>  Root SSH authorized_keys file (seals ssh.authorized_keys.root + ssh.listen=2222)
  --tpm2                        Seal credentials with TPM2 (default if /dev/tpmrm0 exists)
  --null-key                    Explicitly opt in to null-key credential sealing
  --allow-insecure-boot         Seal bluefin.install-allow-insecure-boot=1 for unattended non-SB hosts
  --cross-host                  Allow --target-os-disk by-id path that does not exist on this host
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
  elif [[ "$CROSS_HOST" -eq 1 && ! -b "$os_disk" ]]; then
    [[ "$os_disk" == /dev/disk/by-id/* ]] || die "--cross-host requires --target-os-disk under /dev/disk/by-id/"
    [[ "$os_disk" != *usb-* ]] || die "refusing: --target-os-disk ('$os_disk') looks like a USB device"
    return 0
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
  if [[ "$ALLOW_INSECURE_BOOT" -eq 1 ]]; then
    echo "secure-boot-enroll off"
  fi
}

render_sysinstall_dropin() {
  local target_disk="$1"
  cat <<EOF
[Service]
StandardInput=null
StandardError=journal+console
ExecStart=
ExecStart=systemd-sysinstall --variables=yes --erase=yes --reboot=no --mute-console=yes --definitions=/run/bluefin/installer/bluefin/repart.d --kernel=\${BLUEFIN_INSTALL_KERNEL} \$BLUEFIN_INSTALL_ARGS --confirm=no ${target_disk}
EOF
}

parse_usb_boot_num() {
  awk '
    $1 ~ /^Boot[0-9A-Fa-f]{4}\*?$/ {
      num = $1
      sub(/^Boot/, "", num)
      sub(/\*$/, "", num)
      low = tolower($0)
      if (low ~ /(usbwwid\(|usb\()/ && concrete == "") {
        concrete = num
      }
      if (low ~ /(usb|bluefin)/ && fallback == "") {
        fallback = num
      }
    }
    END {
      if (concrete != "") print concrete
      else if (fallback != "") print fallback
    }
  '
}

seal_credential() {
  local mode="$1"
  local name="$2"
  local src="$3"
  local dst="$4"
  if [[ "$mode" == "tpm2" ]]; then
    # Empty PCR mask binds to the host TPM2 SRK without breaking across OS/UKI boot changes.
    systemd-creds encrypt --with-key=tpm2 --tpm2-pcrs="" --name="$name" "$src" "$dst"
  else
    systemd-creds encrypt --with-key=null --name="$name" "$src" "$dst"
  fi
}

verify_release_checksums() {
  local dir="$1"
  local image_name="$2"
  local keyring="${KEYRING:-/usr/lib/systemd/import-pubring.pgp}"
  local sig_file=""
  [[ -f "${dir}/SHA256SUMS" ]] || die "missing SHA256SUMS in ${dir}"
  if [[ -f "${dir}/SHA256SUMS.gpg" ]]; then
    sig_file="${dir}/SHA256SUMS.gpg"
  elif [[ -f "${dir}/SHA256SUMS.asc" ]]; then
    sig_file="${dir}/SHA256SUMS.asc"
  elif [[ -f "${dir}/SHA256SUMS.sig" ]]; then
    sig_file="${dir}/SHA256SUMS.sig"
  else
    die "missing GPG signature for SHA256SUMS in ${dir}"
  fi
  [[ -f "$keyring" ]] || die "PGP keyring not found: ${keyring} (pass --keyring)"

  gpgv --keyring "$keyring" "$sig_file" "${dir}/SHA256SUMS" || die "GPG verification failed for ${sig_file}"

  (
    cd "$dir"
    local line
    line="$(grep -E " [ *]${image_name}\$" SHA256SUMS | head -n1)"
    [[ -n "$line" ]] || exit 1
    printf '%s\n' "$line" | sha256sum -c --ignore-missing -
  ) || die "SHA256 checksum verification failed for ${image_name}"
}

download_release() {
  local tag="$1"
  local dest="$2"
  local ver="${tag#v}"
  local base_url="${BLUEFIN_RELEASE_BASE_URL:-https://github.com/projectbluefin/server/releases/download/${tag}}"
  local img_name="bluefin-server-installer_${ver}.raw"

  command -v curl >/dev/null || die "curl is required for --release"
  command -v gpgv >/dev/null || die "gpgv is required for --release signature verification"

  log "downloading release ${tag} from ${base_url}"
  curl -fsSL -o "${dest}/${img_name}" "${base_url}/${img_name}"
  curl -fsSL -o "${dest}/SHA256SUMS" "${base_url}/SHA256SUMS"
  curl -fsSL -o "${dest}/SHA256SUMS.gpg" "${base_url}/SHA256SUMS.gpg"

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

  # 7. Verify loader.conf rendering (with and without secure-boot-enroll off)
  local loader_out
  loader_out="$(ALLOW_INSECURE_BOOT=0 render_loader_conf)"
  grep -q '^default bluefin-server-installer_\*@homelab-node$' <<<"$loader_out" || die "self-test failed: bad loader.conf"
  if grep -q '^secure-boot-enroll off$' <<<"$loader_out"; then
    die "self-test failed: secure-boot-enroll off set without --allow-insecure-boot"
  fi
  loader_out="$(ALLOW_INSECURE_BOOT=1 render_loader_conf)"
  grep -q '^secure-boot-enroll off$' <<<"$loader_out" || die "self-test failed: missing secure-boot-enroll off"
  log "PASS: generated loader.conf matches contract"

  # 8. Verify sysinstall drop-in rendering preserves homelab args
  local dropin_out
  dropin_out="$(render_sysinstall_dropin /dev/disk/by-id/nvme-Micron_2450_MTFDKBA1T0TFK_214632E64A2A)"
  grep -Fq -- '--definitions=/run/bluefin/installer/bluefin/repart.d' <<<"$dropin_out" || die "self-test failed: missing --definitions"
  # shellcheck disable=SC2016
  grep -Fq -- '--kernel=${BLUEFIN_INSTALL_KERNEL}' <<<"$dropin_out" || die "self-test failed: missing --kernel"
  # shellcheck disable=SC2016
  grep -Fq -- '$BLUEFIN_INSTALL_ARGS' <<<"$dropin_out" || die "self-test failed: missing BLUEFIN_INSTALL_ARGS"
  grep -Fq -- '--confirm=no /dev/disk/by-id/nvme-Micron_2450_MTFDKBA1T0TFK_214632E64A2A' <<<"$dropin_out" || die "self-test failed: bad sysinstall drop-in"
  log "PASS: generated sysinstall drop-in preserves installer + homelab args"

  # 9. Verify efibootmgr BootNext parsing prefers concrete UsbWwid/USB() over generic stub
  local boot_num
  boot_num="$(printf 'Boot0001* Fedora\tHD(...)\nBoot2001* EFI USB Device\tRC\n' | parse_usb_boot_num)"
  [[ "$boot_num" == "2001" ]] || die "self-test failed: expected BootNext 2001, got '${boot_num}'"
  boot_num="$(printf 'Boot2001* EFI USB Device\tRC\nBoot0000* EFI USB Device (USB DISK)\tPciRoot(0x0)/Pci(0x14,0x0)/USB(2,0)/UsbWwid(24a9,205a,0,7605873)\n' | parse_usb_boot_num)"
  [[ "$boot_num" == "0000" ]] || die "self-test failed: expected concrete USB entry 0000, got '${boot_num}'"
  log "PASS: parse_usb_boot_num prefers concrete USB entry over generic stub"

  # 10. Verify --cross-host accepts non-USB by-id and rejects USB by-id
  CROSS_HOST=1 validate_target_os_disk /dev/sdb /dev/disk/by-id/nvme-mock
  log "PASS: --cross-host accepts non-USB by-id"
  if bash -c "CROSS_HOST=1; $(declare -f die validate_target_os_disk); validate_target_os_disk /dev/sdb /dev/disk/by-id/usb-mock" 2>/dev/null; then
    die "self-test failed: --cross-host accepted USB by-id"
  fi
  log "PASS: --cross-host refuses USB by-id"

  log "all self-tests passed"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --image) IMAGE="$2"; shift 2 ;;
    --release) RELEASE="$2"; shift 2 ;;
    --keyring) KEYRING="$2"; shift 2 ;;
    --usb) USB_DEV="$2"; shift 2 ;;
    --target-os-disk) TARGET_OS_DISK="$2"; shift 2 ;;
    --butane) BUTANE_FILE="$2"; shift 2 ;;
    --passphrase-file) PASSPHRASE_FILE="$2"; shift 2 ;;
    --ssh-authorized-keys) SSH_AUTHORIZED_KEYS_FILE="$2"; shift 2 ;;
    --tpm2) KEY_MODE="tpm2"; shift ;;
    --null-key) KEY_MODE="null-key"; shift ;;
    --allow-insecure-boot) ALLOW_INSECURE_BOOT=1; shift ;;
    --cross-host) CROSS_HOST=1; shift ;;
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
if [[ -n "$SSH_AUTHORIZED_KEYS_FILE" && ! -f "$SSH_AUTHORIZED_KEYS_FILE" ]]; then
  die "--ssh-authorized-keys file not found: $SSH_AUTHORIZED_KEYS_FILE"
fi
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
  log "DRY-RUN: usb=${USB_DEV} target_os_disk=${TARGET_OS_DISK} butane=${BUTANE_FILE} key_mode=${RESOLVED_KEY_MODE} allow_insecure_boot=${ALLOW_INSECURE_BOOT} set_bootnext=${SET_BOOTNEXT}"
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
partprobe "$USB_DEV" 2>/dev/null || partx -u "$USB_DEV" 2>/dev/null || blockdev --rereadpt "$USB_DEV" 2>/dev/null || true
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

if [[ "$ALLOW_INSECURE_BOOT" -eq 1 ]]; then
  INSECURE_SRC="${TMPDIR}/allow-insecure-boot"
  printf '1' > "$INSECURE_SRC"
  seal_credential "$RESOLVED_KEY_MODE" \
    "bluefin.install-allow-insecure-boot" \
    "$INSECURE_SRC" \
    "${MOUNT_DIR}/loader/credentials/bluefin.install-allow-insecure-boot.cred"
fi

if [[ -n "$SSH_AUTHORIZED_KEYS_FILE" ]]; then
  seal_credential "$RESOLVED_KEY_MODE" \
    "ssh.authorized_keys.root" \
    "$SSH_AUTHORIZED_KEYS_FILE" \
    "${MOUNT_DIR}/loader/credentials/ssh.authorized_keys.root.cred"

  SSH_LISTEN_SRC="${TMPDIR}/ssh-listen"
  printf '2222' > "$SSH_LISTEN_SRC"
  seal_credential "$RESOLVED_KEY_MODE" \
    "ssh.listen" \
    "$SSH_LISTEN_SRC" \
    "${MOUNT_DIR}/loader/credentials/ssh.listen.cred"
fi

sync
umount "$MOUNT_DIR"
log "USB installer stick prepared successfully on ${USB_DEV}"

if [[ "$SET_BOOTNEXT" -eq 1 ]]; then
  command -v efibootmgr >/dev/null || die "efibootmgr is required for --set-bootnext"
  BOOT_NUM="$(efibootmgr | parse_usb_boot_num)"
  [[ -n "$BOOT_NUM" ]] || die "could not locate USB boot entry in efibootmgr"
  efibootmgr -n "$BOOT_NUM"
  log "set UEFI BootNext=${BOOT_NUM}"
fi
