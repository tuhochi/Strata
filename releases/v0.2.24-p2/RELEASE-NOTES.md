# Strata v0.2.24-p2 für Apple Silicon

Dieser Wartungsrelease übernimmt die geprüften strukturierten Ausgabe-Korrekturen aus v0.2.11-p7 auf die v0.2.24-Basis. Komponente: **0.1.72.2**. Apple Silicon und macOS 15 oder neuer; Modelle sind nicht enthalten.

- LLE-4: JSON-Token-Masken bleiben bei Bild-Embeddings aktiv. Sämtliche GENI-Optionen stehen vor dem Embedding-Dateipfad. Gezielte Regressionen bieten EOS vor der schließenden JSON-Klammer an und prüfen die tatsächliche Maskenverwendung für json_object und json_schema.
- LLE-3: Format, Maskenstatus, tatsächlich beobachteter Maskeneinsatz, Rückfall und Validierungsmodus werden je Anfrage protokolliert. Der HTTP-Header X-Strata-Request-ID verbindet die Anfrage mit den internen Generierungen. Die Trace-Abschlusslogik erhält die bestehende Fehlerbehandlung auch ohne Diagnoseobjekt.
- JSON-Schema wird vollständig nachvalidiert; der benötigte Validator ist im privaten Runtime-Paket enthalten. Nicht unterstützte Maskengrammatiken bleiben als Rückfall sichtbar, ungültige Antworten werden nicht als Erfolg ausgegeben.
- Portable Übernahme über fork/apply-structured-output.sh mit Prüfsumme, Vorschau, Konfliktverweigerung und wiederholbarer Anwendung; beide Quelllayouts sind geprüft. Der native Mac-Build führt die Regressionen vor der Kompilierung aus.

Die beigefügten Berichte dokumentieren die vollständigen Server-, Terminal- und Fork-Tests, den nativen Mac-Build, eine frische signierte Installation und Regressionen gegen die mitgelieferte ARM-Python-Laufzeit. Die gezielten Bild-Protokolltests verwenden einen synthetischen Encoder und einen separaten simulierten Engine-Prozess. Echte Modelltests folgen nach der Installation und sind nicht Bestandteil dieser vor Veröffentlichung erstellten Paketnachweise. Ein Geschwindigkeitsvergleich ist nicht durchgeführt; es gibt keine Geschwindigkeitszusage. CUDA, HIP und SYCL sind mit diesem Mac-Paket nicht hardwaregeprüft.

Explizit installieren: install-fork.sh --version v0.2.24-p2. Ein bestehender Dienst wird erst nach gesonderter Aktivierung umgestellt. Der globale patched-Branch und GitHub Latest werden durch diesen Wartungstag nicht geändert. Tokenlimit, Abbruch und nicht vollständig von der Grammatik unterstützte Vorgaben bleiben gesonderte mögliche Fehlerfälle; die Nachvalidierung bleibt aktiv.

Tickets: LLE-3, LLE-4. Herkunft, Prüfungen und Signaturen: BUILD-REPORT.json, SOURCE-VALIDATION.json, INSTALLATION-VALIDATION.json, SCHEMA-VALIDATION.json und SHA256SUMS.
