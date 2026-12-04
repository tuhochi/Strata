# Strata v0.2.11-p7 für Apple Silicon

Behebt LLE-4 auf Basis von v0.2.11-p6: Bei Anfragen mit Bildern wird die JSON-Token-Maske für `json_object` und `json_schema` an die native Engine übergeben. Sämtliche Engine-Optionen stehen vor dem Embedding-Dateipfad. Ein zu frühes EOS wird in den gezielten Regressionstests von der Maske abgewiesen. Vollständige JSON-/Schema-Nachvalidierung und Anfrageprotokollierung bleiben aktiv.

Komponente: **0.1.57.7**. Signierte Terminal- und Metal-Pakete mit eigener Python-Laufzeit; Apple Silicon und macOS 15 oder neuer. Modelle sind nicht enthalten.

## Installation

`install-fork.sh --version v0.2.11-p7` installiert den expliziten Wartungsrelease. Für einen bestehenden Dienst zuerst ein separates Installationsverzeichnis verwenden und erst in einem bestätigten Leerlauffenster aktivieren. Der neuere globale Latest-Release und der `patched`-Branch werden nicht zurückgesetzt.

## Prüfungen und Grenzen

Die beigefügten Berichte dokumentieren die tatsächlich bestandenen Tests, den nativen Mac-Build, eine frische signierte Installation sowie Bild-/Text-Protokolltests mit der mitgelieferten ARM-Python-Laufzeit. Der portable Patch enthält Korrektur und Tests für beide unterstützten Quellcode-Layouts.

Die gezielten Bildtests verwenden ein synthetisches PNG, einen simulierten Bildencoder und einen separaten simulierten Engine-Prozess. **Ein echter Modelltest mit p7 und ein Laufzeitvergleich sind noch nicht durchgeführt.** Die Veröffentlichung aktiviert keinen laufenden Dienst. Native Langläufe mit synthetischen Avisos und die produktive Abnahme bleiben nach dem späteren Dienstwechsel erforderlich. Es gibt keine Geschwindigkeitszusage.

Tokenlimit, Abbruch und nicht vollständig durch die Maskengrammatik unterstützte Schemavorgaben bleiben eigenständige Fehlerfälle; die Nachvalidierung wird nicht abgeschaltet. CUDA, HIP und SYCL sind mit diesem Mac-Paket nicht hardwaregeprüft.

Ticket: LLE-4. Herkunft, Prüfsummen und Signaturen: BUILD-REPORT.json, SOURCE-VALIDATION.json, INSTALLATION-VALIDATION.json, SCHEMA-VALIDATION.json und SHA256SUMS.
