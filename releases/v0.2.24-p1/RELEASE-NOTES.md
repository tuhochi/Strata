# Strata v0.2.24-p1

Basis: Upstream v0.2.24; Terminal 0.2.24-p1, Metal-Engine und Control 0.1.72.1.

Enthält die Fork-Patches für deklarierte Tool-Namen, Responses-Namespaces und JSON-Maskierung. Die signierten Pakete unterstützen Apple Silicon ab macOS 15. Terminal, private Python-Laufzeit und Metal-Engine sind enthalten; Modellgewichte sind separat. Dies ist kein Desktop-DMG.

Installation: `sh install-fork.sh --version v0.2.24-p1` nach Download von `install-fork.sh` aus diesem Release.

Die vollständigen Prüfergebnisse stehen in REGRESSION-VALIDATION.json. Dort dokumentierte CPU- oder Desktop-Diagnosefehler werden nur nach erneutem Vergleich mit der aktuellen unveränderten Upstream-Version eingeordnet; sie zählen nicht als bestanden. INSTALLATION-VALIDATION.json prüft die signierten Pakete mit ausgeblendeten Quell- und Build-Verzeichnissen, ohne Modelle oder LLM-Server zu starten. Es wurden keine neuen Inferenz- oder Geschwindigkeitsmessungen durchgeführt. CUDA/HIP/SYCL und Windows wurden nicht auf Hardware geprüft. Bekannte JSON-Schema-Grenzen, insbesondere uniqueItems, bleiben bestehen.
