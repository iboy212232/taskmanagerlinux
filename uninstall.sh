#!/bin/sh
# Usuwa instalację z install.sh: program, wpis w menu, ustawienia i skrót Ctrl+Shift+Esc w KDE.
set -eu
LIB="$HOME/.local/lib/taskmanagerlinux"
BIN="$HOME/.local/bin/taskmanagerlinux"
DESKTOP="$HOME/.local/share/applications/taskmanagerlinux.desktop"
CONF="${XDG_CONFIG_HOME:-$HOME/.config}/taskmanagerlinux"

rm -rf "$LIB" "$BIN" "$DESKTOP" "$CONF"
command -v update-desktop-database >/dev/null && update-desktop-database "$(dirname "$DESKTOP")" 2>/dev/null || true

# KDE: bez tego skrót zostaje w ustawieniach jako martwy wpis
if [ "${XDG_CURRENT_DESKTOP:-}" = KDE ] && command -v gdbus >/dev/null; then
    gdbus call --session --dest org.kde.kglobalaccel --object-path /kglobalaccel \
        --method org.kde.KGlobalAccel.unregister taskmanagerlinux.desktop _launch >/dev/null 2>&1 || true
fi
echo "Task Manager has been uninstalled."
