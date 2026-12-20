# Fork-Updates ausführen

Ein vollständiges Update einschließlich Commit, Tag, signierten Apple-Silicon-Paketen
und GitHub-Release startet mit:

```sh
bash fork/update-release.sh v0.2.24
```

Für eine weitere Korrektur derselben Upstream-Version zuerst die geprüfte Korrektur
im Fork committen und eine neue Patch-Revision angeben:

```sh
bash fork/update-release.sh v0.2.24 --patch 2
```

Der Aufruf veröffentlicht tatsächlich. Für eine begrenzte Ausführung gibt es
`--phase prepare`, `--phase validate`, `--phase build` und `--phase stage`.
`--help` zeigt alle Parameter. `--builder` wählt einen SSH-Host, standardmäßig
`atlas`. Der Builder startet keine Modelle oder LLM-Server und verändert keine
Service-Profile. Der private Signierschlüssel bleibt auf dem Release-Rechner.
Die Automatisierung greift nicht auf den Mac Studio zu.

## Voraussetzungen

Der Ausgangsstand muss sauber und committet sein. Benötigt werden Python mit
venv/pip, Git mit Push-Zugriff auf den Fork, Node/npm, CMake/Ninja, ein C++-Compiler,
rsync, SSH zum Apple-Silicon-Builder und der bereits eingerichtete Signierschlüssel.
Das Bash-Skript richtet unter `~/.cache/strata-fork/maintenance-venv` eine isolierte
Python-Umgebung ein. `STRATA_FORK_PYTHON` kann eine vorhandene Umgebung auswählen.
Der Python-Hauptlauf verwendet einen eigenen temporären Ordner außerhalb von Git;
die übrigen Prüfungen verwenden `/tmp`. CMake und Ninja kommen aus dieser Umgebung.

## Ablauf

1. Offiziellen Tag holen, eigenen Versionsbranch anlegen und Upstream mergen.
   Exakt bekannte Versionskonflikte werden anhand der gemeinsamen Basis erkannt.
   Zusätzliche Änderungen in denselben Dateien verlangen eine Prüfung.
2. Versionsmetadaten, README und exportierten Fork-Patch erneuern und einzeln stagen.
   Den geprüften Quellstand committen.
3. Unabhängige Python-, Server-, Host- und Fork-Tests parallel ausführen. Die
   TUI-Walk-Tests laufen nach dem Python-Hauptlauf. CPU-Bau und Tests laufen parallel.
   Bekannte CPU-Fehler werden erneut am aktuellen unveränderten Upstream geprüft;
   neue oder abweichende Fehler blockieren die Veröffentlichung.
4. Gleichzeitig Metal-Engine, Bildleser und Terminal auf dem Builder aus einem
   isolierten Checkout desselben exakten Commits bauen. Signieren erst nach den Tests.
5. Pakete lokal signieren. Auf dem Builder in einem frischen Pfad mit Leerzeichen
   installieren und prüfen; Quell- und Build-Verzeichnisse sind dabei vorübergehend
   ausgeblendet und werden auch bei einem Prüffehler wiederhergestellt.
6. Tatsächliche Testnachweise und deutsche Release-Notizen erzeugen. Prüfsummen
   und Signaturen verifizieren und Release-Dateien einzeln stagen und committen.
7. Zuerst den unveränderlichen Tag pushen und den erfolgreichen GitHub-Workflow
   abwarten. Downloads prüfen. Erst danach `patched` pushen und verifizieren,
   dass GitHub genau dieses Release als „Latest“ meldet.

Die Tests sind unabhängig von der Veröffentlichung ausführbar. Ein passender
Quellcommit und die Wartungsumgebung bilden den Schlüssel für gespeicherte
Prüfergebnisse. Erfolgreiche Einzelschritte werden nur bei identischen Eingaben
und unverändertem Protokoll wiederverwendet; fehlgeschlagene Abnahmeprüfungen laufen erneut.
CPU-Diagnosen dürfen bei identischen Eingaben auch ihren fehlgeschlagenen Messwert
wiederverwenden. Der Abgleich mit dem aktuellen Original und die Prüfung auf neue
Fehler laufen dabei immer erneut; ein Fehler wird dadurch nicht zum bestandenen Test.
Eine Quellkorrektur entwertet die vorherigen Test- und Build-Nachweise.
Eine enge Ausnahme gilt für reine Änderungen an den Wartungsskripten und ihrer
Dokumentation: Identische Laufzeit- und Testeingaben werden per Git-Vergleich belegt,
deren Ergebnisse mit dem tatsächlich getesteten Vorgängercommit ausgewiesen und
nur die betroffenen Wartungstests neu ausgeführt. Die Pakete werden neu gebaut.
Bei den beiden ausdrücklich erfassten Hy4-Testdateien kann nach einer reinen
Fixture-Korrektur der vollständige diagnostische Erstlauf erhalten bleiben.
Alle ursprünglich fehlgeschlagenen Module und beide geänderten Module werden
erneut geprüft. Der Bericht weist Erstlauf und Nachprüfung getrennt aus; er
behauptet keinen zweiten vollständigen Lauf. Änderungen am Laufzeitcode verlangen
immer einen neuen vollständigen Lauf.

Der Desktop-Browsertest gehört zur Diagnose; die Desktop-App wird hier nicht
ausgeliefert. Sein bekannter `Page.navigate`-Timeout kann nur eingeordnet werden,
wenn genau dieser einzelne Fehler am aktuellen Original reproduziert wurde und
die Browserdateien bytegleich sind. Er bleibt im Bericht ein Fehler, kein bestandener Test.
Dasselbe gilt seit 0.2.35 für den Browsertest `a system browser inherits the environment
recorded before AppImage hooks`: Ein als Snap installiertes Chromium hat ein eigenes `/tmp`
und meldet `ERR_FILE_NOT_FOUND`.

Der Konfigurations-Snapshot liest die AMD-Karten des Wartungsrechners. Mit einer
gfx103x-Karte (bolder: Raphael-iGPU, gfx1036) erhalten simulierte HIP-Maschinen die
RX-6000-Regel. Diese Fehler werden nur eingeordnet, wenn genau dieselben Fälle am aktuellen
Original fehlschlagen und beide Stände die ganze Snapshot-Suite ohne Host-AMD-Karte bestehen.
Auch sie bleiben im Bericht Fehler.

## Fehler beheben und wiederaufnehmen

Bei einem unbekannten Merge-Konflikt hält der Ablauf an. Konflikte fachlich prüfen,
die betroffenen Dateien einzeln stagen und denselben Aufruf mit `--resume` wiederholen:

```sh
bash fork/update-release.sh v0.2.24 --resume
```

Bei einem Testfehler stehen Befehl, Laufzeit, Exit-Code und Protokoll unter
`~/.cache/strata-fork/pipeline/<Fork-Tag>/`. Eine notwendige Quellkorrektur prüfen,
den Patch mit `python fork/refresh-patch.py` erneuern, Dateien einzeln stagen und
committen. Derselbe Aufruf setzt das Update mit neuem Prüflauf fort, solange noch
keine Pakete für diese Revision signiert wurden. Danach eine neue Patch-Revision
verwenden. Vorhandene Release-Verzeichnisse und Tags werden nicht überschrieben.

Ein Skript kann beliebige fachliche Fehler nicht zuverlässig selbst reparieren.
Es korrigiert nur die getesteten Versionsanpassungen. Neue Fehler oder Konflikte
werden sichtbar gemeldet; Tests werden nicht entfernt und Fehler nicht pauschal
ignoriert. Die automatische Veröffentlichung ist kein Ersatz für ein Review
neuer Upstream-Funktionen. Inferenz, Geschwindigkeit und CUDA/HIP/SYCL-Hardware
werden von diesem Ablauf nicht geprüft und im Release als nicht ausgeführt genannt.
