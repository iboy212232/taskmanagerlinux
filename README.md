# Task Manager for Linux

A task manager that looks and works like the one in Windows 10: the same tabs,
the "Fewer / More details" view, usage heat colors and the same keyboard shortcuts.
Written in Python (PySide6). It reads data straight from `/proc` and `/sys`.

The interface is in **English** or **Polish**, chosen automatically from your system language.

![Processes tab](docs/procesy.png)

| Performance | Fewer details |
|---|---|
| ![Performance tab](docs/wydajnosc.png) | ![Compact view](docs/kompakt.png) |

## Features

- **Processes** grouped like in Windows: Apps, Background processes, System processes.
  Apps are recognized from `.desktop` files, including Steam games and Flatpak apps.
- **CPU, Memory, Disk and GPU columns** with heat colors and totals in the header.
- **Performance:** 60-second graphs for the CPU, memory, every disk, network adapter
  and graphics card (NVIDIA, AMD, Intel).
- **Startup:** enable or disable apps that start when you log in.
- **Users, Details, Services:** processes per user, a full list with PID and priority,
  systemd services with start, stop and restart.
- **Process actions:** end task, end process tree, force end (SIGKILL), suspend and resume,
  set priority and processor affinity. For other users' processes it asks for your password through polkit.
- **Lightweight:** about 5% of one CPU core at a 1-second refresh. It stops collecting data while minimized.

## Requirements

Python 3.10 or newer, PySide6 and psutil.

| System | Command |
|---|---|
| Fedora | `sudo dnf install python3-pyside6 python3-psutil` |
| Arch Linux | `sudo pacman -S pyside6 python-psutil` |
| Other (pip) | `pip install --user PySide6 psutil` |

## Installation

```bash
git clone https://github.com/iboy212232/taskmanagerlinux.git
cd taskmanagerlinux
./install.sh
```

The installer does not need sudo. It copies the program to `~/.local/lib/taskmanagerlinux`
and adds "Task Manager" to your app menu. After updating the code, run `./install.sh` again.

To run it without installing, from the project folder:

```bash
python3 -m taskmanager
```

### Uninstalling

```bash
./uninstall.sh
```

This removes the program, the menu entry, the program's settings and the Ctrl+Shift+Esc shortcut in KDE.

## Keyboard shortcuts

| Shortcut | Action |
|---|---|
| Del, Alt+E | End task |
| Ctrl+Tab / Ctrl+Shift+Tab | Next / previous tab |
| F5 | Refresh now |
| Ctrl+F, Esc | Search by name or PID, clear search |
| Shift+F10, Menu key | Context menu |
| Alt+F / Alt+O / Alt+V | File / Options / View menu (Polish: Alt+P / Alt+O / Alt+W) |

### Ctrl+Shift+Esc

**KDE Plasma:** open *System Settings → Keyboard → Shortcuts*, add the "Task Manager" app
and assign **Ctrl+Shift+Esc** to its launch action. If the shortcut is assigned but does not work,
run `./install.sh` again inside the KDE session.

**Other desktops:** assign a shortcut to the command `~/.local/bin/taskmanagerlinux`
in your desktop's keyboard settings.

## Differences from Windows

- No "App history" tab: Linux does not keep usage history.
- No Network column in Processes: per-process network traffic needs root access.
- "Memory" is RSS minus shared memory, an approximation of the "private working set".
- Per-process GPU: NVIDIA through NVML, AMD and Intel through `/proc/<pid>/fdinfo`. Without data it shows "—".
- Windows priority classes are mapped to `nice` values (High = -10, Low = 19, and so on).

## License

[MIT + No Capture License (MITNC-1.1)](LICENSE). A source-available license, not OSI open source.
You may use, modify and distribute the code, but some companies that train AI models are excluded
(see section 2 of the `LICENSE` file).
