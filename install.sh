#!/bin/sh
# Instalacja dla bieżącego użytkownika (bez sudo). Odinstalowanie: ./uninstall.sh
set -eu
LIB="$HOME/.local/lib/taskmanagerlinux"
BIN="$HOME/.local/bin/taskmanagerlinux"
DESKTOP="$HOME/.local/share/applications/taskmanagerlinux.desktop"

if [ "${1:-}" = "--uninstall" ]; then
    exec "$(dirname "$0")/uninstall.sh"
fi

python3 -c "import PySide6, psutil" 2>/dev/null || {
    echo "PySide6 or psutil is missing. Fedora: sudo dnf install python3-pyside6 python3-psutil (see README for other systems)" >&2
    exit 1
}

# kopia, nie link: przeniesienie folderu z kodem nie zepsuje instalacji
mkdir -p "$LIB/taskmanager" "$(dirname "$BIN")" "$(dirname "$DESKTOP")"
cp "$(dirname "$0")"/taskmanager/*.py "$LIB/taskmanager/"

cat > "$BIN" <<EOF
#!/bin/sh
PYTHONPATH="$LIB" exec python3 -m taskmanager "\$@"
EOF
chmod +x "$BIN"

# nazwa pliku = setDesktopFileName w app.py: dzięki temu Wayland łączy okno z ikoną
cat > "$DESKTOP" <<EOF
[Desktop Entry]
Type=Application
Name=Task Manager
Name[pl]=Menedżer zadań
GenericName=Task Manager
GenericName[pl]=Menedżer zadań
Comment=Processes, performance, startup apps and services, Windows 10 style
Comment[pl]=Procesy, wydajność, autostart i usługi w stylu Windows 10
Exec=$BIN
Icon=utilities-system-monitor
Terminal=false
Categories=System;Monitor;
Keywords=task;manager;process;menedżer;zadań;procesy;
EOF

command -v update-desktop-database >/dev/null && update-desktop-database "$(dirname "$DESKTOP")" 2>/dev/null || true
echo "Installed: $BIN and a menu entry (Task Manager / Menedżer zadań)."

# KDE może pamiętać kombinację dla nieaktywnej akcji. Aktywuj tylko
# istniejące przypisanie użytkownika, bez zmieniania innych skrótów.
if [ "${XDG_CURRENT_DESKTOP:-}" = KDE ] && command -v gdbus >/dev/null; then
    kde_accel() {
        method=$1
        shift
        gdbus call --session --dest org.kde.kglobalaccel --object-path /kglobalaccel \
            --method "org.kde.KGlobalAccel.$method" "$@"
    }
    action="['taskmanagerlinux.desktop', '_launch', 'Menedżer zadań', 'Uruchom Menedżer zadań']"
    if [ "$(kde_accel shortcut "$action" 2>/dev/null || true)" = '([117440512],)' ]; then
        # Qt Ctrl+Shift+Esc, flaga SetPresent
        kde_accel setShortcut "$action" '[117440512]' 2 >/dev/null || echo "Check the shortcut in KDE System Settings." >&2
    fi
fi
