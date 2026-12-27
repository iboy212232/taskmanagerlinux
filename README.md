# Menedżer zadań dla Linuksa

Menedżer zadań, który wygląda i działa jak ten z Windows 10: te same zakładki, tryb „Mniej / Więcej szczegółów” i te same skróty klawiszowe.

## Uruchomienie

Wymagania: Python 3.10+, PySide6, psutil (Fedora: `sudo dnf install python3-pyside6 python3-psutil`).

```bash
python3 -m taskmanager
```

### Instalacja dla bieżącego użytkownika

Uruchom `./install.sh` bez sudo. Instalator dodaje „Menedżer zadań” do menu
i kopiuje kod do `~/.local/lib/taskmanagerlinux`. Po zmianie kodu ponów
instalację i otwórz program ponownie. Do usunięcia służy `./uninstall.sh` (usuwa też ustawienia programu i skrót Ctrl+Shift+Esc w KDE).

Po zminimalizowaniu okna zbieranie danych i historia wykresów są wstrzymane.
Po przywróceniu okna program wraca do wybranej szybkości odświeżania.
Adresy i prędkość łącza są sprawdzane co 10 sekund lub po zmianie listy
interfejsów. Liczniki ruchu są odczytywane przy każdym odświeżeniu.

## Zakładki

| Zakładka | Co pokazuje | Skąd dane |
|---|---|---|
| Procesy | Aplikacje / Procesy w tle / Procesy systemowe, kolumny CPU, Pamięć, Dysk, GPU z kolorowaniem | `/proc`, pliki `.desktop` |
| Wydajność | Wykresy 60 s: CPU, Pamięć, każdy dysk, karta sieciowa, GPU | `/proc`, `/sys`, NVML |
| Autostart | Wpisy XDG autostart, włącz/wyłącz | `~/.config/autostart`, `/etc/xdg/autostart` |
| Użytkownicy | Zalogowani użytkownicy i ich procesy | `/proc`, `psutil.users()` |
| Szczegóły | Płaska lista wszystkich procesów z PID, stanem, priorytetem | `/proc` |
| Usługi | Usługi systemd (systemowe i użytkownika), start/stop/restart | `systemctl` |

## Skróty klawiszowe

| Skrót | Działanie |
|---|---|
| Del, Alt+E | Zakończ zadanie |
| Ctrl+Tab / Ctrl+Shift+Tab | Następna / poprzednia zakładka |
| F5 | Odśwież teraz |
| Ctrl+F, Esc | Szukaj w Procesach/Szczegółach, wyczyść |
| Shift+F10, klawisz Menu | Menu kontekstowe |
| Alt+P/O/W | Menu Plik / Opcje / Widok |

Na KDE Plasma po instalacji otwórz **Ustawienia systemowe → Klawiatura → Skróty**.
Dodaj aplikację „Menedżer zadań”, przypisz **Ctrl+Shift+Esc** do akcji uruchamiania
i zastosuj zmiany. Jeśli kombinacja jest już przypisana do tej aplikacji, ale
nie działa, ponów `./install.sh` w sesji KDE. Instalator używa `gdbus`, aby
aktywować akcję z tym jednym skrótem. Inne przypisania pozostają bez zmian.
Na pozostałych pulpitach przypisz skrót do programu `~/.local/bin/taskmanagerlinux`
w ustawieniach środowiska.

## Różnice względem Windows

- Brak zakładki „Historia aplikacji”: Linux nie zapisuje historii zużycia.
- Brak kolumny Sieć w Procesach: ruch sieciowy per proces wymaga roota/eBPF.
- „Pamięć” to RSS minus pamięć współdzielona (przybliżenie „prywatnego zestawu roboczego”).
- GPU per proces: NVIDIA przez NVML, AMD/Intel przez `/proc/<pid>/fdinfo`. Gdy brak danych, pokazuje „—”.
- Priorytety Windows są odwzorowane na wartości `nice` (Wysoki = -10, Niski = 19 itd.).
- Operacje na cudzych procesach i usługach systemowych proszą o hasło przez polkit.
- Aplikacje Flatpak trafiają na razie do „Procesy w tle”.
