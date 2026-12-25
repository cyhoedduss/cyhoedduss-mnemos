#!/usr/bin/env bash
set -euo pipefail

REPO_URL="${CYHOEDDUSS_REPO:-https://github.com/cyhoedduss/cyhoedduss-mnemos.git}"
REF_TAG="${CYHOEDDUSS_REF:-v3.3.1}"
INSTALL_DIR="${CYHOEDDUSS_DIR:-$HOME/MNEMOS}"
VENV_DIR="$INSTALL_DIR/.venv-next"
PREFIX_BIN="${PREFIX:-/data/data/com.termux/files/usr}/bin"

echo "=========================================="
echo "  CYHOEDDUSS-MNEMOS v3.3.1 Installer"
echo "=========================================="

if command -v pkg >/dev/null 2>&1; then
    echo "[1/4] Memperbarui paket Termux..."
    pkg update -y
    pkg install -y python python-cryptography git nodejs
else
    echo "[1/4] Melewati pkg (bukan Termux), memeriksa python3 & git..."
    command -v python3 >/dev/null 2>&1 || { echo "Error: python3 tidak ditemukan."; exit 1; }
    command -v git >/dev/null 2>&1 || { echo "Error: git tidak ditemukan."; exit 1; }
    command -v node >/dev/null 2>&1 || echo "Catatan: node (Node.js) tidak ditemukan; dibutuhkan hanya untuk provider deepseek_web."
fi

echo "[2/4] Menyiapkan repositori di $INSTALL_DIR..."
if [ -d "$INSTALL_DIR/.git" ]; then
    git -C "$INSTALL_DIR" fetch --tags origin
    git -C "$INSTALL_DIR" checkout "$REF_TAG"
    if git -C "$INSTALL_DIR" symbolic-ref -q HEAD >/dev/null; then
        git -C "$INSTALL_DIR" pull --ff-only
    fi
else
    git clone --branch "$REF_TAG" --depth 1 "$REPO_URL" "$INSTALL_DIR"
fi

echo "[3/4] Menyiapkan virtual environment & dependensi..."
PY_BIN="$(command -v python3 || command -v python)"
if [ ! -d "$VENV_DIR" ]; then
    "$PY_BIN" -m venv --system-site-packages "$VENV_DIR"
fi
"$VENV_DIR/bin/python" -m pip install --upgrade pip setuptools wheel
"$VENV_DIR/bin/pip" install --retries 5 --timeout 60 -e "$INSTALL_DIR"
"$VENV_DIR/bin/python" -c "import httpx, cryptography, prompt_toolkit, cyhoedduss.app, cyhoedduss.hermes_terminal_ui, cyhoedduss.providers.model_discovery, cyhoedduss.providers.model_probe"

DEFAULT_PREFIX="/data/data/com.termux/files/usr"
if [ -n "${CYHOEDDUSS_DIR:-}" ] && [ "$INSTALL_DIR" != "$HOME/MNEMOS" ] && [ "${PREFIX:-$DEFAULT_PREFIX}" = "$DEFAULT_PREFIX" ] && [ "${CYHOEDDUSS_WRITE_LAUNCHER:-0}" != "1" ]; then
    echo "[4/4] Melewati launcher $PREFIX_BIN/cyhoedduss (CYHOEDDUSS_DIR terisolasi; set PREFIX atau CYHOEDDUSS_WRITE_LAUNCHER=1 untuk menulis)."
else
    echo "[4/4] Memasang launcher ke $PREFIX_BIN/cyhoedduss..."
    mkdir -p "$PREFIX_BIN"
    cat << LAUNCHER > "$PREFIX_BIN/cyhoedduss"
#!/usr/bin/env bash
exec "$VENV_DIR/bin/cyhoedduss" "\$@"
LAUNCHER
    chmod 755 "$PREFIX_BIN/cyhoedduss"
fi

echo ""
echo "Instalasi CYHOEDDUSS-MNEMOS v3.3.1 selesai!"
echo "Commit   : $(git -C "$INSTALL_DIR" rev-parse --short HEAD)"
echo "Jalankan : cyhoedduss"
echo "Setup    : cyhoedduss setup"
echo "Opsional : termux-setup-storage (untuk akses /sdcard/Download/cyhoedduss-storage)"
echo "Jadwal   : cyhoedduss --install-scheduler (opsional, butuh termux-api)"
echo "Web UI   : Pasang WebView Kiosk (opsional, uk.nktnet.webviewkiosk) untuk tampilan fullscreen otomatis."
echo ""
echo "Atur fullscreen WebView Kiosk:"
echo "Masuk ke:"
echo "Settings → Appearance"
echo "  * Address Bar Mode = Hidden"
echo "  * Immersive Mode = Always On"
echo "  * Floating Toolbar Mode = Hidden"
echo "  * Show Loading Progress Bar = Off"
