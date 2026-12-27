# Menedżer zadań dla Linuksa

Menedżer zadań, który wygląda i działa jak ten z Windows 10: te same zakładki,
tryb „Mniej / Więcej szczegółów”, kolorowanie zużycia i te same skróty klawiszowe.
Napisany w Pythonie (PySide6), czyta dane prosto z `/proc` i `/sys`.

*A Windows 10–style Task Manager for Linux (Python + Qt). The interface is in Polish.*

![Zakładka Procesy](docs/procesy.png)

| Wydajność | Mniej szczegółów |
|---|---|
| ![Zakładka Wydajność](docs/wydajnosc.png) | ![Tryb kompaktowy](docs/kompakt.png) |

## Co potrafi

- **Procesy** pogrupowane jak w Windows: Aplikacje, Procesy w tle, Procesy systemowe.
  Aplikacje są rozpoznawane po plikach `.desktop`, także gry ze Steama i programy Flatpak.
- **Kolumny CPU, Pamięć, Dysk i GPU** z kolorowaniem i sumą w nagłówku.
- **Wydajność:** wykresy z ostatnich 60 sekund dla procesora, pamięci, każdego dysku,
  karty sieciowej i karty graficznej (NVIDIA, AMD, Intel).
- **Autostart:** włączanie i wyłączanie programów uruchamianych przy logowaniu.
- **Użytkownicy, Szczegóły, Usługi:** procesy według użytkownika, pełna lista z PID i priorytetem,
  usługi systemd ze startem, zatrzymaniem i restartem.
- **Akcje na procesach:** zakończ, zakończ drzewo, wymuś (SIGKILL), wstrzymaj i wznów,
  zmień priorytet i koligację procesora. Dla cudzych procesów program prosi o hasło przez polkit.
- **Lekki:** przy odświeżaniu co sekundę zużywa ok. 5% jednego rdzenia procesora.
  Po zminimalizowaniu okna przestaje zbierać dane.

## Wymagania

Python 3.10 lub nowszy, PySide6 i psutil.

| System | Polecenie |
|---|---|
| Fedora | `sudo dnf install python3-pyside6 python3-psutil` |
| Arch Linux | `sudo pacman -S pyside6 python-psutil` |
| Inne (pip) | `pip install --user PySide6 psutil` |

## Instalacja

```bash
git clone https://github.com/<twoje-konto>/taskmanagerlinux.git
cd taskmanagerlinux
./install.sh
```

Instalator nie potrzebuje sudo. Kopiuje program do `~/.local/lib/taskmanagerlinux`
i dodaje „Menedżer zadań” do menu aplikacji. Po aktualizacji kodu uruchom `./install.sh` ponownie.

Bez instalacji, prosto z folderu:

```bash
python3 -m taskmanager
```

### Odinstalowanie

```bash
./uninstall.sh
```

Usuwa program, wpis w menu, ustawienia programu i skrót Ctrl+Shift+Esc w KDE.

## Skróty klawiszowe

| Skrót | Działanie |
|---|---|
| Del, Alt+E | Zakończ zadanie |
| Ctrl+Tab / Ctrl+Shift+Tab | Następna / poprzednia zakładka |
| F5 | Odśwież teraz |
| Ctrl+F, Esc | Szukaj po nazwie lub PID, wyczyść |
| Shift+F10, klawisz Menu | Menu kontekstowe |
| Alt+P / Alt+O / Alt+W | Menu Plik / Opcje / Widok |

### Ctrl+Shift+Esc

**KDE Plasma:** otwórz *Ustawienia systemowe → Klawiatura → Skróty*, dodaj aplikację
„Menedżer zadań” i przypisz **Ctrl+Shift+Esc** do akcji uruchamiania. Jeśli skrót jest
przypisany, ale nie działa, uruchom `./install.sh` ponownie w sesji KDE.

**Inne pulpity:** przypisz skrót do polecenia `~/.local/bin/taskmanagerlinux`
w ustawieniach klawiatury swojego środowiska.

## Różnice względem Windows

- Nie ma zakładki „Historia aplikacji”, bo Linux nie zapisuje historii zużycia.
- Nie ma kolumny Sieć w Procesach: ruch sieciowy na proces wymaga uprawnień roota.
- „Pamięć” to RSS minus pamięć współdzielona, czyli przybliżenie „prywatnego zestawu roboczego”.
- GPU na proces: NVIDIA przez NVML, AMD i Intel przez `/proc/<pid>/fdinfo`. Gdy brak danych, widać „—”.
- Priorytety z Windows są zamienione na wartości `nice` (Wysoki = -10, Niski = 19 itd.).

## Licencja

[MIT + No Capture License (MITNC-1.1)](LICENSE). Licencja typu „source-available”, nie OSI Open Source.
Pozwala na używanie, zmienianie i rozpowszechnianie kodu, ale wyklucza pewne firmy trenujące modele AI
(szczegóły w sekcji 2 pliku `LICENSE`).
