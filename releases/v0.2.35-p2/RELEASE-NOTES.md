# Strata v0.2.35-p2

Basis: Upstream v0.2.35; Terminal 0.2.35-p2, Metal-Engine und Control 0.1.85.2.

Enthält die Fork-Patches für deklarierte Tool-Namen, Responses-Namespaces und JSON-Maskierung. Ein vom Server abgebrochener Request erhält auf allen API-Routen eine eindeutige Antwort (HTTP 503 mit Retry-After vor Antwortbeginn, sonst ein Fehler-Event); getrennte Clients erhalten keine Antwort mehr. Optional schützen STRATA_GUARD_HTTP_READS=1 und STRATA_SOCKET_DIAGNOSTICS=1 das Lesen von HTTP-Anfragen bei verlorenem Socket-Deskriptor bzw. protokollieren dessen Lebenszyklus. Der AVX-512-Kernel für q5_K-Skalarprodukte rundet die Minimum-Summe wie die AVX2-Referenz nur einmal (bisher wich er auf CPUs mit AVX-512 ab dem zweiten Block im letzten Bit ab). Die signierten Pakete unterstützen Apple Silicon ab macOS 15. Terminal, private Python-Laufzeit und Metal-Engine sind enthalten; Modellgewichte sind separat. Dies ist kein Desktop-DMG.

Installation: `sh install-fork.sh --version v0.2.35-p2` nach Download von `install-fork.sh` aus diesem Release.

Die vollständigen Prüfergebnisse stehen in REGRESSION-VALIDATION.json. Dort dokumentierte CPU- oder Desktop-Diagnosefehler werden nur nach erneutem Vergleich mit der aktuellen unveränderten Upstream-Version eingeordnet; sie zählen nicht als bestanden. INSTALLATION-VALIDATION.json prüft die signierten Pakete mit ausgeblendeten Quell- und Build-Verzeichnissen, ohne Modelle oder LLM-Server zu starten. Es wurden keine neuen Inferenz- oder Geschwindigkeitsmessungen durchgeführt. CUDA/HIP/SYCL und Windows wurden nicht auf Hardware geprüft. Bekannte JSON-Schema-Grenzen, insbesondere uniqueItems, bleiben bestehen.
