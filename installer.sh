#!/usr/bin/env bash
set -euo pipefail

REPO_URL="${CYHOEDDUSS_REPO:-https://github.com/cyhoedduss/cyhoedduss-mnemos.git}"
REF_TAG="${CYHOEDDUSS_REF:-v2.9.0}"
INSTALL_DIR="${CYHOEDDUSS_DIR:-$HOME/MNEMOS}"
VENV_DIR="$INSTALL_DIR/.venv-next"
PREFIX_BIN="${PREFIX:-/data/data/com.termux/files/usr}/bin"

echo "=========================================="
echo "  CYHOEDDUSS-MNEMOS v2.9.0 Installer"
echo "=========================================="

if command -v pkg >/dev/null 2>&1; then
    echo "[1/4] Memperbarui paket Termux..."
    pkg update -y
    pkg install -y python python-cryptography git
else
    echo "[1/4] Melewati pkg (bukan Termux), memeriksa python3 & git..."
    command -v python3 >/dev/null 2>&1 || { echo "Error: python3 tidak ditemukan."; exit 1; }
    command -v git >/dev/null 2>&1 || { echo "Error: git tidak ditemukan."; exit 1; }
fi

echo "[2/4] Menyiapkan repositori di $INSTALL_DIR..."
if [ -d "$INSTALL_DIR/.git" ]; then
    git -C "$INSTALL_DIR" fetch --tags origin
    git -C "$INSTALL_DIR" fetch --depth 1 origin tag "$REF_TAG" 2>/dev/null || true
    git -C "$INSTALL_DIR" checkout "$REF_TAG" 2>/dev/null || git -C "$INSTALL_DIR" pull --ff-only
else
    git clone --branch "$REF_TAG" --depth 1 "$REPO_URL" "$INSTALL_DIR" 2>/dev/null \
        || git clone "$REPO_URL" "$INSTALL_DIR"
fi

echo "[3/4] Menyiapkan virtual environment & dependensi..."
PY_BIN="$(command -v python3 || command -v python)"
if [ ! -d "$VENV_DIR" ]; then
    "$PY_BIN" -m venv --system-site-packages "$VENV_DIR"
fi
"$VENV_DIR/bin/python" -m pip install --upgrade pip setuptools wheel
"$VENV_DIR/bin/pip" install --retries 5 --timeout 60 -e "$INSTALL_DIR"

echo "[4/4] Memasang launcher ke $PREFIX_BIN/cyhoedduss..."
mkdir -p "$PREFIX_BIN"
cat << LAUNCHER > "$PREFIX_BIN/cyhoedduss"
#!/usr/bin/env bash
exec "$VENV_DIR/bin/cyhoedduss" "\$@"
LAUNCHER
chmod 755 "$PREFIX_BIN/cyhoedduss"

echo ""
echo "Instalasi CYHOEDDUSS-MNEMOS v2.9.0 selesai!"
echo "Jalankan : cyhoedduss"
echo "Setup    : cyhoedduss setup"
echo "Opsional : termux-setup-storage (untuk akses /sdcard/Download/cyhoedduss-storage)"
