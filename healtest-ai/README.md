# HealTest AI (v2)

HealTest AI is a local, zero-cloud, self-healing UI test automation framework in Python using **Playwright** and **Pytest**. It fingerprints elements, scores compatible DOM candidates (attributes + spatial layout) across main frames and iframes, optionally consults a local Ollama LLM in an uncertain score band, validates uniqueness/visibility/enabled state, retries the action, and generates auditable HTML, Markdown, JSON, and JUnit XML reports.

## Features (v2)

- **Weighted DOM + Spatial Similarity**: Combines `difflib` string matching (`text`, `id`, `label`, `parent_path`), Jaccard `classes` overlap, exact `tag`/`role`/`type` checks, and bounding-box spatial similarity (`x`, `y`, `width`, `height`, viewport-relative position). Legacy fingerprints without bounding boxes remain supported seamlessly.
- **Iframe Support**: Collects candidates across the main frame and all child `<iframe>`s, remembers the owning frame, and executes validation and retries inside the correct frame.
- **Local LLM Fallback (Ollama)**: Scores $\ge 0.75$ heal immediately; scores in the uncertain band (`0.55–0.74`) consult a local Ollama model via `http://localhost:11434/api/generate` with strict JSON parsing and graceful offline fallback; scores $< 0.55$ fail honestly.
- **Strict Validation**: Every healed element (scoring or LLM) must match **exactly 1** visible, enabled element.
- **CI Integration & Reporting**:
  - `reports/junit.xml` marks healed tests with `<property name="healtest_status" value="healed" />`
  - `reports/heal_summary.md` lists every healed selector with `"Please update these selectors in code"`
  - `reports/heal_report.html` shows method (`scoring` / `llm`), score, LLM reason, top 3 candidates, and a comparison breakdown
  - `.github/workflows/ci.yml` runs tests with LLM fallback disabled, appends `heal_summary.md` to the GitHub job summary, and uploads reports as artifacts
- **Committed Baselines**: `data/fingerprints.json` is committed so tests run independently of ordering; use `UPDATE_BASELINE=1` or `--update-baseline` to refresh baselines intentionally.

## Install

Python 3.10+ is required.

### Linux / macOS
```bash
cd healtest-ai
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e ".[dev,llm]"
playwright install --with-deps chromium
```

### Windows (PowerShell)
```powershell
cd healtest-ai
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -e ".[dev,llm]"
playwright install chromium
```

## Installing Ollama (Optional Local LLM)

1. Install Ollama from [ollama.com](https://ollama.com/download) (Windows, macOS, or Linux).
2. Pull the default local model (`qwen2.5:3b` or `llama3.2`):
   ```bash
   ollama pull qwen2.5:3b
   ```
3. Ensure the Ollama server is running locally on port `11434`:
   ```bash
   ollama serve
   ```
   *(If Ollama is not running, HealTest AI logs a warning and falls back to rejecting uncertain-band heals rather than crashing.)*

## Running Tests

### Run with LLM Fallback Enabled (default)
```bash
# Linux / macOS
HEALTEST_RESET_HISTORY=true pytest -v
```
```powershell
# Windows PowerShell
$env:HEALTEST_RESET_HISTORY="true"; pytest -v
```

### Run without LLM Fallback (CI / Deterministic Mode)
```bash
# Linux / macOS
HEALTEST_RESET_HISTORY=true ENABLE_LLM_FALLBACK=false pytest -v
```
```powershell
# Windows PowerShell
$env:HEALTEST_RESET_HISTORY="true"; $env:ENABLE_LLM_FALLBACK="false"; pytest -v
```

### Refreshing Committed Baselines
Only refresh `data/fingerprints.json` intentionally after verifying UI changes:
```bash
UPDATE_BASELINE=1 pytest tests/test_login_v1.py tests/test_iframe.py -k "v1 or learn" -v
# or using the pytest CLI flag:
pytest --update-baseline tests/test_login_v1.py -v
```

### Generate Reports Standalone
```bash
healtest-report --history data/heal_history.json --output reports/heal_report.html --markdown reports/heal_summary.md
```

## Results

Observed full-suite run (`29` total tests across `v1`, `v2`, `v3`, `iframe`, `real_bug`, generic strategies, scorer unit tests, and mocked LLM unit tests):

| Metric | Count |
| --- | --- |
| Total tests | 29 |
| Passed | 29 |
| Healed by scoring | 12 |
| Healed by LLM | 1 |
| Correctly rejected | 3 |

## Configuration Reference

| Variable | Default | Purpose |
| --- | --- | --- |
| `HEALTEST_THRESHOLD` | `0.75` | Minimum score for automatic scoring heal |
| `HEALTEST_MARGIN` | `0.10` | Minimum gap over runner-up candidate |
| `HEALTEST_UNCERTAIN_LOW` | `0.55` | Lower bound of LLM uncertain band |
| `HEALTEST_UNCERTAIN_HIGH` | `0.74` | Upper bound of LLM uncertain band |
| `ENABLE_LLM_FALLBACK` | `true` | Enable/disable Ollama fallback (`HEALTEST_ENABLE_LLM` also supported) |
| `HEALTEST_OLLAMA_MODEL` | `qwen2.5:3b` | Local Ollama model name |
| `HEALTEST_OLLAMA_URL` | `http://localhost:11434` | Local Ollama endpoint |
| `HEALTEST_LLM_MIN_CONFIDENCE` | `0.7` | Minimum LLM confidence to accept heal |
| `UPDATE_BASELINE` | `false` | Refresh `data/fingerprints.json` (`--update-baseline` also supported) |
| `HEALTEST_RESET_HISTORY` | `false` | Clear `data/heal_history.json` at start of run |
| `APP_VERSION` | `v1` | Demo app version (`v1`, `v2`, or `v3`) |

## Known Limitations

- **Shadow DOM & Canvas**: Candidate collection queries light DOM and same-origin/srcdoc `<iframe>`s; closed shadow roots, `<canvas>` UIs, and cross-origin restricted frames cannot be inspected by DOM scripts.
- **LLM Latency & Non-Determinism**: Querying a local 3B model adds 0.5–3s per uncertain-band failure and requires `ENABLE_LLM_FALLBACK=false` in headless CI where Ollama is not installed.
- **Wrong-Heal Risk**: While the `0.10` margin check, `0.70` LLM confidence gate, and uniqueness/visibility/enabled validator mitigate false positives, tests must still assert functional business outcomes after healed actions.
- **Iframe Baseline Capture**: `SmartPage` action methods target the main page by default on first capture; iframe baselines should be seeded via `frame_locator` or committed to `data/fingerprints.json`.
