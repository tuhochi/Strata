# Strata v0.2.11-p6 für Apple Silicon

Wartungsrelease auf Basis von v0.2.11-p5. Engine/Terminal-Komponente: 0.1.57.6. Quellstand: 90db9899d8cf71666bb23ef362e474d6355c1960. Ticket: LLE-3.

## JSON-Schema und Anfrageprotokollierung

Schema-Antworten werden vollständig nach dem gewählten JSON-Schema-Draft nachvalidiert. Das Paket enthält jsonschema 4.26.0; fehlt die Bibliothek in einer abweichenden Installation, werden Schema-Anfragen abgelehnt. json_object und normale Textantworten bleiben verfügbar.

Unterstützte Schema-Vorgaben können zusätzlich die Generierung mit llguidance-Masken beschränken. Die Paketprüfung bestätigt dies unter anderem für Typen, Pflichtfelder, Zusatzfelder, Array-Längen, Enums, Muster und lokale Referenzen. uniqueItems, Bedingungen und Feldabhängigkeiten sind in der geprüften Maskenbibliothek nicht vollständig abbildbar: Im JSON-only-Pfad wird der Maskenrückfall sichtbar protokolliert und jede Antwort nachvalidiert; ungültige Antworten werden als Fehler ausgegeben. Im strikten Tool-Modus bleiben nicht kompilierbare Schema-Grammatiken Fehler. Es wird keine vollständige Token-Masken-Unterstützung beliebiger Schemas behauptet.

Monitor und strukturierte Logzeilen unterscheiden Formatvorgabe, Schema-Maskenstatus, beobachteten Einsatz, Rückfall, Tool-Namensmaske und Validierungsmodus. Neue Diagnosezeilen enthalten keine Prompt-, Schema- oder Antwortinhalte. X-Strata-Request-ID entspricht der Anfrage-ID im Monitor und Log; interne Generierungsschritte behalten getrennte IDs. Ein zukünftiger Gateway-Logger kann den Header zur Zuordnung verwenden; das Gateway wird in diesem Release nicht geändert.

## Wiederverwendung

fork/patches/structured-output.patch und fork/apply-structured-output.sh erlauben die getrennte Übernahme der Schema-Korrektur. Prüfsumme, unverändernde Vorprüfung, Konfliktverweigerung und wiederholte Anwendung sind für die Quelllayouts von v0.2.11-p5 und v0.2.24-p1 getestet. Die anschließende Regression über fork/check-structured-output.sh besteht auch auf v0.2.24-p1. Unbekannte zukünftige Konflikte müssen geprüft werden und werden nicht still überschrieben.

## Prüfungen und Auslieferung

1.560 Server-/Release-Werkzeugtests und 14.237 Unterprüfungen erfolgreich; 14 plattform-/ausstattungsabhängige Tests übersprungen. 2.710 Terminaltests und 404 Unterprüfungen erfolgreich; 53 übersprungen. Zusätzlich 126 native Regressionstests, der Metal-Runtime-Test, 13 Installationsprüfungen und 14 Schema-Paketprüfungen erfolgreich. SOURCE-VALIDATION.json und INSTALLATION-VALIDATION.json enthalten Umfang und Grenzen.

Signierte Terminal- und Metal-Pakete für Apple Silicon ab macOS 15. Keine Hardware-Aussage für CUDA, HIP, SYCL oder Windows. Dieses Release ersetzt nicht den neueren globalen Stable-Kanal.

Die GitHub-Veröffentlichung erfolgt vor dem produktiven Deployment. Live-Modellabnahme und Vergleich mit p5 (Zeit bis zum ersten Token, Tokens/s und Gesamtdauer, jeweils mehrere Läufe) folgen auf Mac Studio. Nachweise: https://lfs.app.hochi.at/metallon/server-configuration-lle3-p6/devices/macstudio/llm/releases/2026-12-04-strata-p6/README.md . Bis zu dieser Abnahme wird keine Aussage über unveränderte Inferenzgeschwindigkeit gemacht. DEX-13 bleibt zunächst bei json_object.
