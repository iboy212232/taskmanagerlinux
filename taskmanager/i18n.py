"""Język interfejsu: polski na polskim systemie, angielski na każdym innym (QLocale czyta LANG/LC_*)."""
from PySide6.QtCore import QLocale

LOCALE = QLocale.system().name()  # np. "pl_PL", "en_US"
PL = QLocale.system().language() == QLocale.Language.Polish


def tr(text):
    return text if PL else EN.get(text, text)


def num(text):
    """Liczby zapisane przez Pythona ("11,211.8") po polsku: "11 211,8"."""
    return text.translate({ord(","): " ", ord("."): ","}) if PL else text


# Nazwy jak w angielskim Menedżerze zadań Windows 10, gdzie istnieją odpowiedniki.
EN = {
    # okno, menu, skróty
    "Menedżer zadań": "Task Manager",
    "Procesy": "Processes", "Wydajność": "Performance", "Autostart": "Startup", "Użytkownicy": "Users",
    "Szczegóły": "Details", "Usługi": "Services",
    "&Wysoka": "&High", "&Normalna": "&Normal", "&Niska": "&Low", "W&strzymana": "&Paused",
    "&Plik": "&File", "&Uruchom nowe zadanie": "&Run new task", "&Zakończ": "E&xit",
    "&Opcje": "&Options", "&Zawsze na wierzchu": "&Always on top",
    "&Widok": "&View", "&Odśwież teraz": "&Refresh now", "&Szybkość aktualizacji": "&Update speed",
    "&Grupuj według typu": "&Group by type", "&Rozwiń wszystko": "&Expand all", "&Zwiń wszystko": "&Collapse all",
    "Wpisz nazwę lub PID, aby wyszukać (Ctrl+F)": "Type a name or PID to search (Ctrl+F)",
    # akcje i okna dialogowe
    "Zakończ zadanie": "End task", "Zakończ proces": "End process",
    "Zakończ drzewo procesów": "End process tree", "Wymuś zakończenie (SIGKILL)": "Force end (SIGKILL)",
    "Wstrzymaj (SIGSTOP)": "Suspend (SIGSTOP)", "Wznów (SIGCONT)": "Resume (SIGCONT)",
    "Ustaw priorytet": "Set priority", "Ustaw koligację…": "Set affinity…",
    "Otwórz lokalizację pliku": "Open file location", "Przejdź do szczegółów": "Go to details",
    "Koligacja procesora": "Processor affinity", "<Wszystkie procesory>": "<All processors>",
    "Uruchom nowe zadanie": "Create new task",
    "Wpisz nazwę programu, a zostanie on uruchomiony:": "Type the name of a program and it will be opened:",
    "Czy chcesz zakończyć proces „{}”?\n\nNiezapisane dane mogą zostać utracone.":
        "Do you want to end “{}”?\n\nUnsaved data may be lost.",
    "Czy chcesz zakończyć drzewo procesów „{}”?\n\nNiezapisane dane mogą zostać utracone.":
        "Do you want to end the process tree of “{}”?\n\nUnsaved data may be lost.",
    "Ta operacja wymaga uprawnień administratora.\nCzy kontynuować?":
        "This operation requires administrator privileges.\nDo you want to continue?",
    "Operacja nie powiodła się": "The operation failed",
    "Proces musi mieć przypisany co najmniej jeden procesor.": "The process must be assigned at least one processor.",
    "Nie można uruchomić „{}”:\n{}": "Cannot run “{}”:\n{}",
    "Proces już nie istnieje": "The process no longer exists",
    "Włącz": "Enable", "Wyłącz": "Disable", "Uruchom": "Start", "Zatrzymaj": "Stop", "Uruchom ponownie": "Restart",
    "⌃ Mniej szczegółów": "⌃ Fewer details", "⌄ Więcej szczegółów": "⌄ More details",
    # procesy
    "Aplikacje": "Apps", "Procesy w tle": "Background processes", "Procesy systemowe": "System processes",
    "Nazwa": "Name", "Pamięć": "Memory", "Dysk": "Disk", "Stan": "Status", "Nazwa użytkownika": "User name",
    "Pamięć (prywatna)": "Memory (private)", "Wątki": "Threads", "Priorytet": "Priority",
    "Wiersz polecenia": "Command line", "Użytkownik": "User",
    "Uruchomiony": "Running", "Uśpiony": "Sleeping", "Oczekuje na we/wy": "Waiting for I/O", "Zombie": "Zombie",
    "Zatrzymany": "Stopped", "Śledzony": "Traced", "Bezczynny": "Idle", "Martwy": "Dead",
    "Czas rzeczywisty": "Realtime", "Wysoki": "High", "Powyżej normalnego": "Above normal", "Normalny": "Normal",
    "Poniżej normalnego": "Below normal", "Niski": "Low",
    "Gra Steam ({})": "Steam game ({})",
    # autostart i usługi
    "Źródło": "Source", "Polecenie": "Command", "Plik": "File", "Włączony": "Enabled", "Wyłączony": "Disabled",
    "Nie dotyczy": "Not applicable", "System": "System",
    "Opis": "Description", "Uruchamianie": "Startup type", "Zakres": "Scope",
    "Uruchomiona": "Running", "Zatrzymana": "Stopped", "Błąd": "Failed", "Uruchamiana": "Starting",
    "Zatrzymywanie": "Stopping", "Przeładowanie": "Reloading",
    # wydajność
    "Dysk {}": "Disk {}", "% wykorzystania w ciągu 60 sekund": "% Utilization over 60 seconds",
    "Wykorzystanie": "Utilization", "Szybkość": "Speed", "Czas działania": "Up time",
    "Szybkość podstawowa": "Base speed", "Gniazda": "Sockets", "Rdzenie": "Cores",
    "Procesory logiczne": "Logical processors", "Wirtualizacja": "Virtualization",
    "Obsługiwana": "Supported", "Nieobsługiwana": "Not supported", "Pamięć podręczna {}": "{} cache",
    "Użycie pamięci": "Memory usage", "W użyciu": "In use", "Dostępne": "Available", "Zatwierdzone": "Committed",
    "Buforowane": "Cached", "Plik wymiany": "Swap",
    "Czas aktywności": "Active time", "Średni czas odpowiedzi": "Average response time",
    "Szybkość odczytu": "Read speed", "Szybkość zapisu": "Write speed", "Pojemność": "Capacity", "Typ": "Type",
    "Urządzenie": "Device",
    "Przepływność (linia ciągła: odbieranie, przerywana: wysyłanie)": "Throughput (solid: receive, dashed: send)",
    "Wysyłanie": "Send", "Odbieranie": "Receive", "Nazwa karty": "Adapter name", "Typ połączenia": "Connection type",
    "Szybkość łącza": "Link speed", "Adres IPv4": "IPv4 address", "Adres IPv6": "IPv6 address",
    "{}\nW: {} O: {}": "{}\nS: {} R: {}",
    "Dedykowana pamięć GPU": "Dedicated GPU memory", "Temperatura GPU": "GPU temperature",
}
