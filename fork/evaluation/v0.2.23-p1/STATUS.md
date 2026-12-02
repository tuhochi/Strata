# Lokales Fork-Update auf v0.2.23-p1

Stand: 2026-12-02. Der lokale Port auf Upstream v0.2.23 (`4560d03793482ef367294cfbd86a4df8d5679e72`) ist abgeschlossen. Zielversion der Fork-Metal-Engine: **0.1.70.1-metal**. Der geprüfte Quellstand liegt auf `fork/v0.2.23-p1`. Die dokumentierten Tests wurden vor dem Merge-Commit ausgeführt. Die signierten Pakete und die separat ausgeführte Installationsprüfung sind im [Release-Verzeichnis](../../../releases/v0.2.23-p1/) dokumentiert. Kein Deployment laufender LLM-Dienste.

## Erhaltene Funktionen

Automatische Beschränkung auf deklarierte Qwen-Tool-Namen, JSON-Tokenmaskierung, Maskenkomposition einschließlich wortausgerichteter Vokabulare, unveränderte Live-Zustände beim spekulativen Lookahead, Responses-Namespace und getrennte Request-IDs. Upstreams neue Verzeichnisstruktur `app/`, `engine/`, `terminal/`, `tools/` und seine aktuellen Dekodierpfade bleiben erhalten. Die öffentlichen Vertrauenseinstellungen des Forks sind erhalten. `fork/LATEST` bleibt auf der bereits veröffentlichten Version v0.2.14-p2, bis eine neue Veröffentlichung tatsächlich geprüft und autorisiert ist.

## Korrekturen beim Abschluss

- Ein neuer Upstream-Test erlaubte Tool-Aufrufe ohne Tokenmasken-Unterstützung. Der Fork verweigert diese bei aktivem Namensschutz. Zwei explizite Tests prüfen nun beide Fälle: Schutz aktiv → HTTP 400; Diagnose-Ausnahme aktiv → HTTP 200. Der Schutz selbst wurde nicht abgeschwächt.
- Das mitgelieferte Fake-Mask-Programm erhält die gleiche frühe Windows-WMI-Absicherung wie die übrigen Einstiegspunkte. Die bestehenden Einstiegspunkt- und Maskenprotokolltests prüfen diese Ergänzung.
- Der JSON-Quellcode-Audit findet den Server jetzt unter `terminal/serve` und unterstützt weiterhin ältere flache Checkouts. Drei neue Layouttests decken beide Varianten und ungültige Verzeichnisse ab. Der Audit kennzeichnet einen uncommitteten Arbeitsstand ausdrücklich.
- Die Update-Anleitung nennt die vollständigen Testabhängigkeiten, ein funktionierendes isoliertes CMake/Ninja und `/tmp` als Linux-Testpfad. `/var/tmp` wird von den Modellordner-Prüfungen bewusst als Systemverzeichnis abgewiesen. Diese Schutzprüfung bleibt unverändert.
- Veröffentlichungsanweisungen sind vereinheitlicht: nach gesonderter Autorisierung zuerst den Tag, danach den Distributionsbranch pushen. Es wird nicht auf noch nicht erzeugte Installationsnachweise verwiesen.

## Tatsächlich ausgeführte Prüfungen

| Prüfung | Ergebnis |
| --- | --- |
| Schutztests ohne Aktivierungsvariablen | 78 bestanden; nach letzter Korrektur erneut bestanden |
| JSON-/Tool-Kompatibilität | 99 bestanden |
| Vollständige Server-Suite | 2536 bestanden, 25 übersprungen, keine Fehler |
| Host-Oberfläche | 2278 bestanden, 146 übersprungen, keine Fehler |
| TUI-Stresstest | 9 Tests und 56 Untertests bestanden |
| Fork-Werkzeuge und Patch-Replay | 22 Tests und 3 Untertests bestanden; nach letzter Korrektur erneut bestanden |
| Vollständiger Terminal-/Setup-Lauf | 6758 bestanden, 111 übersprungen, 7 Fehler, 3646 Untertests bestanden |
| Nachprüfung aller betroffenen Module | 139 bestanden, 3 übersprungen, keine Fehler; 5 Untertests bestanden |
| Lokale CPU-C++-Suite | 198 bestanden, 7 übersprungen, 2 Fehler auch im unveränderten Upstream reproduziert |

Alle sieben Fehler des vollständigen Terminal-/Setup-Laufs sind durch die erfolgreiche Nachprüfung abgedeckt: vier ungeeignete temporäre Datenpfade, zwei Aufrufe des defekten externen CMake-Starters und die fehlende WMI-Absicherung des Fake-Mask-Programms. Ein zweiter vollständiger Hauptlauf wurde nicht durchgeführt. Die Suiten überlappen; ihre Zahlen dürfen nicht addiert werden.

Die CPU-Auffälligkeiten sind `pool_tasks_test` und `quant_parity`. Der isolierte Pool-Nachtest und der unveränderte Upstream laufen jeweils nach 180 Sekunden in den Timeout. Die sieben Q5_K-AVX512-Paritätsabweichungen sind in beiden Builds identisch; Test-, Kernel- und zugehörige CMake-Quellen stimmen mit Upstream überein. Kein Test wurde entfernt, keine Golden-Datei geändert und kein Fehler als bestanden gezählt.

Die isolierte Metal-Kompilierung meldet `strata 0.1.70.1-metal`; ihr CPU-Test besteht. Die kompilierten Engine-Quellen stimmen mit dem gestagten Engine-Stand überein. Dies ist ein Build-Nachweis, keine Echtmodell-Abnahme oder neue Geschwindigkeitsmessung. Temporäre Build- und Testprotokolle bleiben außerhalb des Repositories.

Die Testumgebung nutzt Python 3.13.12 sowie die gepinnten Laufzeit-, Entwickler- und Build-Abhängigkeiten; die optionale vollständige JSON-Schema-Nachprüfung ist in den Tests installiert. Quellen, Versionen, Befehle und Einzelergebnisse stehen in [VALIDATION.json](VALIDATION.json). Der Patch-Export ist gegen seinen SHA-256-Wert im Git-Index geprüft und lässt sich auf die unveränderte Upstream-Basis anwenden.

## Grenzen und verbleibende Veröffentlichungsschritte

Bekannte Grenzen von llguidance, insbesondere `uniqueItems`, bleiben bestehen. Die optionale vollständige Schema-Nachprüfung im ausgelieferten Terminal wird durch diesen Port nicht automatisch zur Pflichtabhängigkeit. Die erfolgreichen Namensschutztests sind keine allgemeine JSON-Schema-Garantie.

Die signierten Installationspakete aus Quellcommit `1e8a11a5b70a667aaa05918ecdf8c85c058b76dc` bestehen alle 13 gesonderten Installationsprüfungen. Nicht ausgeführt: Echtmodell-Abnahme der neuen Fork-Engine, CUDA/HIP/SYCL-Builds und Hardwaretests, Windows-CI oder Umstellung laufender LLM-Dienste. Das laufende LLM-Profil bleibt unverändert.
