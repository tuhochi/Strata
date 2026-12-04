# Gepatchte Apple-Silicon-Pakete

Aktuelle Fork-Version: **v0.2.24-p1**, basierend auf Upstream **v0.2.24**
(`70ac2f24647cbd6c645de9e8916ea30435aa9f86`). Metal-Engine und Control: **0.1.72.1**.

Die signierten Pakete und Prüfnachweise stehen nach erfolgreicher Veröffentlichung
im [Release](https://github.com/tuhochi/Strata/releases/tag/v0.2.24-p1).
Unterstützt werden Apple Silicon und macOS 15 oder neuer. Enthalten sind Terminal,
private Python-Laufzeit und Qwen-Metal-Engine; Modellgewichte sind separat.
Qwen3.6-35B-A3B wird von diesem Mac-Paket nicht unterstützt. Es gibt kein Desktop-DMG.

```sh
curl -fL https://raw.githubusercontent.com/tuhochi/Strata/patched/fork/install.sh -o install-strata-fork.sh
sh install-strata-fork.sh
~/.local/bin/strata-fork --version
```

Für eine feste Version: `sh install-strata-fork.sh --version v0.2.24-p1`.
Ohne Versionsangabe folgt die Installation dem signierten stabilen Fork-Kanal.
Bestehende Upstream-Installationen bleiben getrennt. Der private Signierschlüssel
bleibt ausschließlich auf dem Release-Rechner und gelangt nie auf den Builder.

Updates und neue Patch-Revisionen führt [update-release.sh](update-release.sh) aus.
Der Ablauf, die Wiederaufnahme nach Fehlern und die Grenzen der Automatisierung
stehen in [AUTOMATION.md](AUTOMATION.md). Veröffentlichte Tags und Pakete sind unveränderlich.
Ältere Messungen gelten nicht automatisch für dieses Release. Modellinferenz und
Geschwindigkeit werden durch die Installationstests nicht geprüft.

## Tool-name patch

The base is ncphri's PRs [3800](https://github.com/Niko1221/Strata/pull/3800) and
[4222](https://github.com/Niko1221/Strata/pull/4222), pinned in `release.json`.
Their commits and authorship remain in the fork history. The 0.2.23 port
re-applies the same design to the moved tree; it is not a wholesale copy of
either current PR head. Our additions apply masks to Metal's separate sampling
path, wire requests without a JSON response format, and keep a byte-level name
guard active through prose, thinking, and repeated Qwen XML calls. Speculative
masks are computed against each draft prefix without advancing the live state.

The Python server activates the persistent name guard automatically when a
request offers `tools`. No mask environment variables are required, whether
started by the fork launcher or a custom service profile. `tool_choice: "none"`
removes the tools and leaves ordinary text unconstrained. JSON masking continues
to follow `response_format` or Responses' `text.format` independently.

The guard requires a token-mask engine and llguidance and refuses unsupported
configurations instead of silently decoding freely. It covers Qwen XML function
names, not DeepSeek DSML or arbitrary JSON tool-call spellings. Literal
`<function=...>` examples in generated text are also constrained. Arguments and
the semantic choice among valid tools are not guaranteed by name masking.

Only the optional server override `STRATA_TOOL_MASK_STRICT=0` disables this extra
name guard for diagnostics; unset or `1` keeps request-driven protection active.
It does not disable JSON masking requested by the client. The older
`STRATA_TOOL_MASK` and `STRATA_TOOL_NAME_ENUM` activation flags are no longer read.
The installer wrapper sets none of these flags. CUDA, HIP and SYCL are not claimed
hardware-tested by this Mac release.

## Maintain on bolder, build on atlas

The full checklist for porting these patches to a newer upstream release, with
the conflict hotspots, the test commands, the build and the CI verification:
[PORTING.md](PORTING.md).

```sh
python3 fork/update.py --upstream v0.2.23 --patch 1
# Review conflicts and the source diff; never discard upstream changes blindly.
python3 fork/patch.py --check
cd terminal
STRATA_TOOL_MASK_STRICT=0 python3 -m unittest serve.test_tool_name_constraint serve.test_constrain serve.test_structured
STRATA_TOOL_MASK_STRICT=0 python3 -m pytest tests/terminal
cd ..
# Commit the reviewed source before the build.
python3 fork/release.py build --builder atlas
python3 fork/release.py stage --artifacts ~/.cache/strata-fork/SOURCE_COMMIT/artifacts \
  --key ~/.config/strata-fork/tuhochi/feed-key.json
```

The builder uses an isolated Python environment, pinned runtime/build requirements,
a pinned llama.cpp commit and hash-verified metal-cpp headers. It builds portable
arm64 code with a macOS 15 deployment target, includes the picture reader and kernel
resources, and verifies relocation and CLI imports without starting any server or model on atlas. Atlas never receives
the feed signing key. The package's `BUILD.json` identifies the source commit,
upstream/patch revisions, SDK and compiler. `release.py stage` checks that Control
and engine came from the same source commit before signing.

Real-model acceptance checks run on macstudio, never on atlas.
Run `python3 fork/hardware_probe.py --help` there for those checks.
Then test the installer on a clean Mac installation prefix, including a package
start with the build tree unavailable. Record actual outcomes in the release's
validation report. A successful compile alone is not a model test.

After verification, commit the archives and reports on bolder, tag the artifact
commit, and push the distribution branch and tag:

```sh
git add releases fork/LATEST
git commit -m '[Other] publish verified macOS fork packages'
git tag -a v0.2.23-p1 -m 'Upstream v0.2.23 plus patch 1'
git push origin v0.2.23-p1            # the tag run creates the release
git push origin HEAD:patched          # then the branch run marks it latest
```

Push the branch and the tag in two pushes: a single push starts both runs at
once, and both create the same release.

`main` remains the upstream branch. The `patched` branch publishes the stable feed;
archives live under `releases/<tag>/` and their feed URLs use immutable release tags.
GitHub Release assets can mirror those same archives. Private signing keys,
models and build directories must never be committed. A future upstream pull
request should contain only relevant source changes and tests, without this
fork's distribution tooling or binary archives.

Independent Mac baseline, frozen stress/control suite, performance protocol and manual switch instructions: [evaluation/README.md](evaluation/README.md). The evidence credits the original contributor and keeps original-PR verification separate from fork verification.

The separate [JSON comparison](evaluation/json/COMPARISON-20261106.md) found
partial improvement, with a remaining array length/uniqueness violation and
mask-width errors for automatic tools plus a JSON schema and for final JSON after
a tool result. The successful tool-name tests do not establish full JSON Schema
or JSON-with-tools correctness.

Patch revision p2 corrects the name/schema mask-width composition, with a failing-then-passing real-llguidance regression test. See the [source audit](evaluation/json/AUDIT-20261106.md). It does not add uniqueItems support; its Mac API comparison must be recorded separately from p1.

The [p3 Mac hardware benchmark](evaluation/P3-HARDWARE-20261106.md) now verifies the frozen name tests and all three JSON-plus-tools cases. One schema array case remains invalid. These results are for this Mac/model; other GPU backends remain unverified.

## Strukturierte Ausgaben und Bildmasken ab v0.2.24-p2

Dieser Wartungsrelease übernimmt die geprüften Korrekturen aus v0.2.11-p7 auf die unveränderte v0.2.24-Basis: vollständige JSON-Schema-Nachvalidierung, korrekte Format-/Maskenprotokollierung pro Anfrage sowie JSON-Masken auch bei Bildanfragen. Engine-Schlüssel stehen vor dem GENI-Embedding-Dateipfad. JSON-/Schema-Validierung bleibt aktiv; Abbruch, Tokenlimit und nicht vollständig von der Grammatik unterstützte Vorgaben bleiben gesonderte mögliche Fehlerfälle. Es gibt keine pauschale Geschwindigkeitszusage.

Die unabhängige portable Korrektur aus p7 bleibt mit Prüfsumme, Vorschau, Konfliktverweigerung und wiederholbarer Anwendung erhalten: `sh fork/apply-structured-output.sh --target /pfad/zum/checkout --check`. Beide Quelllayouts werden durch Anwendungstests abgesichert. Der vollständige Fork-Patch wird über `fork/refresh-patch.py` einschließlich neuer Tests und Runtime-Locks aktualisiert. Der native Mac-Build führt `fork/check-structured-output.sh` vor der Kompilierung aus.

Release zuerst signieren, installieren und prüfen, dann mit unveränderlichem Tag veröffentlichen. Den Branch `patched` und globales Latest ausschließlich nach gesonderter Freigabe umstellen. Gerätespezifische Betriebsnachweise gehören nicht in dieses Software-Repository.
