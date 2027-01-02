#!/usr/bin/env bash
set -euo pipefail

REPO_URL="${CYHOEDDUSS_REPO:-https://github.com/cyhoedduss/cyhoedduss-mnemos.git}"
REF_TAG="${CYHOEDDUSS_REF:-v4.2.0}"
INSTALL_DIR="${CYHOEDDUSS_DIR:-$HOME/MNEMOS}"
VENV_DIR="$INSTALL_DIR/.venv-next"
PREFIX_BIN="${PREFIX:-/data/data/com.termux/files/usr}/bin"

echo "=========================================="
echo "  CYHOEDDUSS-MNEMOS v4.2.0 Installer"
echo "=========================================="

if command -v pkg >/dev/null 2>&1; then
    echo "[1/5] Memperbarui paket Termux..."
    pkg update -y
    pkg install -y python python-cryptography git nodejs
else
    echo "[1/5] Melewati pkg (bukan Termux), memeriksa python3 & git..."
    command -v python3 >/dev/null 2>&1 || { echo "Error: python3 tidak ditemukan."; exit 1; }
    command -v git >/dev/null 2>&1 || { echo "Error: git tidak ditemukan."; exit 1; }
    command -v node >/dev/null 2>&1 || echo "Catatan: node (Node.js) tidak ditemukan; dibutuhkan hanya untuk provider deepseek_web."
fi

echo "[2/5] Menyiapkan repositori di $INSTALL_DIR..."
if [ -d "$INSTALL_DIR/.git" ]; then
    if ! git -C "$INSTALL_DIR" diff --quiet || ! git -C "$INSTALL_DIR" diff --cached --quiet; then
        echo "Peringatan: repo di $INSTALL_DIR memiliki perubahan lokal belum di-commit. Amankan dulu dengan 'git stash' atau 'git status'."
        exit 1
    fi
    git -C "$INSTALL_DIR" fetch --tags origin
    git -C "$INSTALL_DIR" checkout "$REF_TAG"
    if git -C "$INSTALL_DIR" symbolic-ref -q HEAD >/dev/null; then
        git -C "$INSTALL_DIR" pull --ff-only
    fi
else
    git clone --branch "$REF_TAG" --depth 1 "$REPO_URL" "$INSTALL_DIR"
fi

echo "[3/5] Menyiapkan virtual environment & dependensi..."
PY_BIN="$(command -v python3 || command -v python)"
if [ ! -d "$VENV_DIR" ]; then
    "$PY_BIN" -m venv --system-site-packages "$VENV_DIR"
fi
"$VENV_DIR/bin/python" -m pip install --upgrade pip setuptools wheel
"$VENV_DIR/bin/pip" install --retries 5 --timeout 60 -e "$INSTALL_DIR"
"$VENV_DIR/bin/python" -c "import httpx, cryptography, prompt_toolkit, cyhoedduss.app, cyhoedduss.hermes_terminal_ui, cyhoedduss.plain_terminal_ui, cyhoedduss.onboarding, cyhoedduss.web_chat.handlers, cyhoedduss.providers.model_discovery, cyhoedduss.providers.model_probe, cyhoedduss_smart_memory"

DEFAULT_PREFIX="/data/data/com.termux/files/usr"
if [ -n "${CYHOEDDUSS_DIR:-}" ] && [ "$INSTALL_DIR" != "$HOME/MNEMOS" ] && [ "${PREFIX:-$DEFAULT_PREFIX}" = "$DEFAULT_PREFIX" ] && [ "${CYHOEDDUSS_WRITE_LAUNCHER:-0}" != "1" ]; then
    echo "[4/5] Melewati launcher $PREFIX_BIN/cyhoedduss (CYHOEDDUSS_DIR terisolasi; set PREFIX atau CYHOEDDUSS_WRITE_LAUNCHER=1 untuk menulis)."
else
    echo "[4/5] Memasang launcher ke $PREFIX_BIN/cyhoedduss..."
    mkdir -p "$PREFIX_BIN"
    cat << LAUNCHER > "$PREFIX_BIN/cyhoedduss"
#!/usr/bin/env bash
exec "$VENV_DIR/bin/cyhoedduss" "\$@"
LAUNCHER
    chmod 755 "$PREFIX_BIN/cyhoedduss"
fi

PROOT_STATUS="tidak dipasang (native opt-in)"
if [ -t 1 ]; then
    C_YELLOW='\033[1;33m'
    C_RED='\033[1;31m'
    C_RESET='\033[0m'
else
    C_YELLOW=''
    C_RED=''
    C_RESET=''
fi
PROOT_WAIT="${CYHOEDDUSS_PROOT_TIMEOUT:-60}"
# Semua login diberi batas waktu: di sebagian kernel proot macet tanpa pesan.
proot_run() {
    timeout -s KILL "$PROOT_WAIT" proot-distro login --isolated debian -- "$@" </dev/null
}
# Uji fork + pipe, pola yang memicu macet.
proot_check() {
    proot_run sh -c 'echo ok | cat' >/dev/null 2>&1
}
proot_hang_notice() {
    printf "%b\n" "${C_RED}  -> proot tidak merespons dalam ${PROOT_WAIT} detik (kemungkinan kernel tidak cocok).${C_RESET}"
    printf "%b\n" "${C_YELLOW}     MNEMOS tetap terpasang. Jangan ketik /python on di perangkat ini.${C_RESET}"
    printf "%b\n" "${C_YELLOW}     Restart HP, lalu (opsional) hapus: proot-distro remove debian${C_RESET}"
    PROOT_STATUS="macet di perangkat ini (proot dilewati)"
}
if command -v pkg >/dev/null 2>&1; then
    echo "[5/5] Memeriksa workspace terisolasi opsional proot-distro Debian..."
    rc=1
    if command -v proot-distro >/dev/null 2>&1; then
        proot_run python3 -I -c "pass" >/dev/null 2>&1 && rc=0 || rc=$?
    fi
    if [ "$rc" = "0" ]; then
        echo "  -> proot-distro + Debian + Python3 sudah siap digunakan."
        PROOT_STATUS="siap (proot-debian)"
    elif [ "$rc" = "137" ]; then
        proot_hang_notice
    else
        INSTALL_PROOT="${CYHOEDDUSS_INSTALL_PROOT:-}"
        if [ -z "$INSTALL_PROOT" ]; then
            if [ -t 0 ]; then
                printf "%b\n" "${C_YELLOW}  Catatan: di sebagian kernel Android proot bisa macet. MNEMOS tetap berjalan tanpa proot.${C_RESET}"
                read -r -p "  Pasang workspace terisolasi proot-distro Debian + Python (~212 MB)? [y/N]: " ANS || ANS=""
                case "${ANS,,}" in
                    y|ya|yes) INSTALL_PROOT="1" ;;
                    *) INSTALL_PROOT="0" ;;
                esac
            else
                INSTALL_PROOT="0"
            fi
        fi

        if [ "$INSTALL_PROOT" = "1" ]; then
            rc=0
            command -v proot-distro >/dev/null 2>&1 || pkg install -y proot-distro || rc=1
            if [ "$rc" = "0" ]; then
                proot_check && rc=0 || rc=$?
                if [ "$rc" != "0" ] && [ "$rc" != "137" ]; then
                    proot-distro install debian && { proot_check && rc=0 || rc=$?; }
                fi
            fi
            if [ "$rc" = "0" ]; then
                PROOT_WAIT=900
                proot_run bash -lc "command -v python3 >/dev/null 2>&1 || (apt-get update && apt-get install -y --no-install-recommends python3 && apt-get clean)" || rc=$?
            fi
            if [ "$rc" = "0" ]; then
                echo "  -> Workspace proot-distro Debian + Python3 berhasil dipasang."
                PROOT_STATUS="siap (proot-debian)"
            elif [ "$rc" = "137" ]; then
                proot_hang_notice
            else
                printf "%b\n" "${C_YELLOW}  -> Peringatan: gagal memasang proot-debian. MNEMOS tetap terpasang (eksekusi Python nonaktif tanpa proot; native opt-in).${C_RESET}"
                PROOT_STATUS="gagal dipasang (native opt-in)"
            fi
        else
            echo "  -> Dilewati. MNEMOS tetap berjalan normal (eksekusi Python nonaktif tanpa proot; native opt-in)."
        fi
    fi
else
    echo "[5/5] Melewati setup proot-distro (bukan Termux)."
fi

VIEW_URL="https://github.com/cyhoedduss/mnemos-view/releases/latest/download/mnemos-view.apk"
VIEW_SHA_URL="https://github.com/cyhoedduss/mnemos-view/releases/latest/download/mnemos-view.apk.sha256"
VIEW_STATUS="tidak dipasang (memakai browser)"
if command -v pkg >/dev/null 2>&1; then
    INSTALL_VIEW="${CYHOEDDUSS_INSTALL_VIEW:-}"
    if [ -z "$INSTALL_VIEW" ] && [ -t 0 ]; then
        read -r -p "  Pasang aplikasi MNEMOS View untuk Web UI (Android 10+)? [y/N]: " ANS || ANS=""
        case "${ANS,,}" in y|ya|yes) INSTALL_VIEW="1" ;; esac
    fi
    if [ "$INSTALL_VIEW" = "1" ]; then
        VIEW_DIR="$HOME/storage/downloads"
        [ -d "$VIEW_DIR" ] || VIEW_DIR="$HOME"
        VIEW_APK="$VIEW_DIR/mnemos-view.apk"
        VIEW_SHA="$(curl -fsSL --retry 3 "$VIEW_SHA_URL" | awk '{print $1}' | tr -d '\r\n' || true)"
        if [[ "$VIEW_SHA" =~ ^[0-9a-fA-F]{64}$ ]] && curl -fsSL --retry 3 -o "$VIEW_APK" "$VIEW_URL" \
            && echo "$VIEW_SHA  $VIEW_APK" | sha256sum -c - >/dev/null 2>&1; then
            VIEW_STATUS="APK diunduh ke $VIEW_APK (ketuk Instal untuk memasang)"
            termux-open "$VIEW_APK" || echo "  -> Buka APK secara manual: $VIEW_APK"
        else
            rm -f "$VIEW_APK"
            VIEW_STATUS="gagal (unduhan atau SHA-256 tidak cocok)"
        fi
    fi
fi

echo ""
echo "Instalasi CYHOEDDUSS-MNEMOS v4.2.0 selesai!"
echo "Commit   : $(git -C "$INSTALL_DIR" rev-parse --short HEAD)"
echo "Sandbox  : $PROOT_STATUS"
echo "Jalankan : cyhoedduss"
echo "Setup    : cyhoedduss setup"
echo "Opsional : termux-setup-storage (untuk akses /sdcard/Download/cyhoedduss-storage)"
echo "Jadwal   : cyhoedduss --install-scheduler (opsional, butuh termux-api)"
echo "Proot    : pkg install -y proot-distro && proot-distro install debian && proot-distro login --isolated debian -- bash -lc 'apt-get update && apt-get install -y --no-install-recommends python3 && apt-get clean'"
echo "Web UI   : MNEMOS View - $VIEW_STATUS"
