# LLE-4: JSON-Maske bei Bildanfragen – p7

Stand: 4. Dezember 2026. Quellcode-Kandidat `v0.2.11-p7`, Komponente `0.1.57.7`, auf Basis des veröffentlichten p6. Noch nicht veröffentlicht oder auf Mac Studio bereitgestellt.

## Ursache und Korrektur

Der Python-Adapter ließ die Constraint-Instanz bei vorhandenen Bild-Embeddings ausdrücklich weg (`and not embeddings`). Deshalb fehlte `mask=1` bei `GENI`, und ein reguläres EOS konnte vor der schließenden JSON-Klammer auftreten. Die nachgelagerte Validierung wies die unvollständige Ausgabe mit `502 structured_output_failed` zurück.

p7 verwendet die Constraint-Instanz auch bei Bildanfragen. Sämtliche Schlüssel, insbesondere `mask=1`, stehen vor dem Embedding-Dateipfad: Der native Parser beendet dort das Lesen der Schlüssel. Das bisherige pauschale Bild-Fallback wird entfernt; die Anfrageprotokollierung weist weiterhin den tatsächlichen Maskenaustausch nach. Der native C++-Code wurde nicht verändert.

## Reproduzierbare Prüfung

`serve/test_vision_json_mask.py` sendet echte HTTP-Anfragen an `/v1/responses`. Der reale Service und Python-Engine-Adapter arbeiten mit einem synthetischen PNG, einem simulierten Bildencoder und dem separaten Fake-Engine-Prozess. Dieser bietet EOS vor der letzten JSON-Klammer an und berücksichtigt Maskenschlüssel nur vor dem Dateipfad, entsprechend dem nativen Parser.

- Vor der Korrektur: beide Bildfälle (`json_object`, `json_schema`) fehlgeschlagen; beide Textkontrollen bestanden.
- Server-/Fork-Gesamtlauf: **1564 bestanden, 14 übersprungen, 14237 Subtests bestanden**, eine Warnung, 296,54 Sekunden. [Ergebnis](server-fork-tests.json).
- Nach der Korrektur: alle vier Fälle bestanden. Geprüft werden gültiger Inhalt, tatsächlicher MK-Maskenaustausch und `constraint_used=true` ohne Fallback im Monitor.
- Der portable Patch wurde für `v0.2.11-p5` und `v0.2.24-p1` geprüft: Vorschau ohne Änderungen, atomare Konfliktverweigerung, Anwendung und wiederholte Anwendung ohne weitere Änderungen.
- Auf dem neueren Layout bestanden zusätzlich 34 Struktur-/Monitor-Tests und 108 Constraint-/Protokolltests.

Der Bildencoder und das Modell sind simuliert. Ein nativer Metal-Modelltest, lange synthetische Avisos mit gemischten Anfragen, Laufzeitmessungen, Paketbau und produktive Abnahme sind noch offen. Tokenlimits, Abbruch oder nicht unterstützte Schemavorgaben bleiben eigenständige Fehlerfälle; die Validierung bleibt aktiv.

## Befehle und Protokolle

Gezielte Tests: `python -m pytest serve/test_vision_json_mask.py -q`. Portabilität: `python -m pytest fork/test_structured_patch.py -q`. Gesamtlauf: `STRATA_TOOL_MASK_STRICT=0 python -m pytest serve fork -n 4 -q`. Python 3.12.3, Runtime-Abhängigkeiten aus dem Fork; temporäres Verzeichnis außerhalb eines Git-Repositories.

- [Reproduktion auf p6](p6-regression.txt)
- [Korrigierte Bild-/Textfälle](p7-regression.txt)
- [Patch-Anwendung](portability.txt)
- [Regressionen im neueren Layout](modern-gate.txt)
