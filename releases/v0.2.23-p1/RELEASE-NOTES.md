# Strata v0.2.23-p1 für Apple Silicon

Upstream Strata 0.2.23 mit den Schutzfunktionen unseres Forks. Terminal-Build und Metal-Engine: **0.1.70.1**, macOS 15 oder neuer, Apple Silicon.

## Enthalten

- Aktuelle Upstream-Basis einschließlich der neuen Verzeichnisstruktur und Dekodierpfade.
- Automatischer Schutz deklarierter Qwen-Tool-Namen, JSON-Tokenmaskierung und korrekte Maskenkomposition beim spekulativen Dekodieren.
- Responses-Namespace-Korrekturen und getrennte Request-IDs.
- Signierte Terminal- und Metal-Pakete aus demselben Quellcommit. Eigene Python-Laufzeit, keine Modelle enthalten und keine Installation eines Compilers nötig.

## Installation und Aktualisierung

```sh
curl -fL https://raw.githubusercontent.com/tuhochi/Strata/patched/fork/install.sh -o install-strata-fork.sh
sh install-strata-fork.sh --version v0.2.23-p1
```

Die Paketdateien, SHA-256-Prüfsummen und Signaturen stehen bei diesem Release bereit. Dies sind Terminal-/Engine-Pakete; eine Desktop-DMG ist nicht enthalten.

## Tatsächlich geprüft

13 von 13 Installationsprüfungen bestanden: frischer Installationsordner bei ausgeblendeten Quell- und Buildverzeichnissen, Signatur- und Dateiprüfung, eigene Python-Laufzeit, identischer Quellcommit von Control und Engine sowie ausführbare Namensschutz-, JSON-Maskenkompositions- und Responses-Namespace-Prüfungen auf ARM. Vorhandene Installationen und Modelle wurden dabei nicht geändert.

Die Regressionsberichte unterscheiden bestandene, übersprungene und fehlgeschlagene Prüfungen. Alle sieben anfänglichen Fehler der großen Terminal-/Setup-Suite sind durch die erfolgreiche Nachprüfung ihrer Module abgedeckt. Zwei zusätzliche CPU-Diagnoseprobleme sind auch im unveränderten Upstream reproduziert; sie werden nicht als bestanden ausgewiesen.

## Grenzen

Keine neue Echtmodell-Abnahme oder Geschwindigkeitsmessung dieser Fork-Version. Die zuvor gemessenen 83–85 Token/s stammen von der offiziellen Engine. Keine CUDA/HIP/SYCL-Hardwarefreigabe. Die bekannten Grenzen der JSON-Schema-Maskierung, insbesondere bei `uniqueItems`, bleiben bestehen. Qwen3.6-35B-A3B wird von diesem Mac-Engine-Paket nicht unterstützt.

Details: `BUILD-REPORT.json`, `REGRESSION-VALIDATION.json` und `INSTALLATION-VALIDATION.json` bei diesem Release.
