## NBA Predictor Setup Guide

This repository now includes a small Python toolchain for collecting NBA game data, training a totals model, and generating quick daily predictions. The steps below mirror the instructions you asked for, with a few niceties for both macOS and Linux users.

---

### 1. Confirm Python 3.8+

```bash
python3 --version
```

If you need an updated interpreter:
- **macOS:** `brew install python3` (install Homebrew first if needed).
- **Ubuntu/Linux:** `sudo apt update && sudo apt install python3 python3-venv python3-pip`

---

### 2. Create an Isolated Environment

```bash
mkdir -p ~/nba-predictor
cd ~/nba-predictor
python3 -m venv venv
source venv/bin/activate
```

You should now see `(venv)` in your prompt. Keep this terminal open while you work.

---

### 3. Install Dependencies

All required libraries are listed in `requirements.txt` at the repo root.

```bash
pip install --upgrade pip
pip install -r /workspace/requirements.txt
```

Packages included: pandas, numpy, scikit-learn, requests, BeautifulSoup, lxml, matplotlib, seaborn, joblib, and Jupyter.

---

### 4. Train the Model (`nba_predictor.py`)

This script downloads Basketball Reference box scores, engineers rolling team stats, trains a random‑forest regressor, and saves helpful artifacts.

```bash
cd /workspace
python3 nba_predictor.py --start-season 2022 --end-season 2024 --include-playoffs
```

Flags you can tweak:
- `--limit-months 3` to grab only the first few months (fast iteration).
- `--no-plots` to skip on-screen charts (PNG files are still saved).
- `--pause 0.5` to reduce the wait between HTTP requests.

Outputs you should see in the repo root:
- `trained_model.pkl` – persisted model (used by other scripts)
- `team_stats.csv` – latest rolling features per team
- `raw_games.csv` / `model_ready_games.csv` – data exports
- `model_diagnostics.png` / `feature_importances.png`

If you encounter SSL issues on macOS, upgrading certifi (`pip install --upgrade certifi`) usually fixes it.

---

### 5. Optional: Jupyter Notebook Workflow

With the virtual environment active:

```bash
jupyter notebook
```

Create a new Python 3 notebook and feel free to copy snippets from `nba_predictor.py` for interactive exploration. The imports you’ll need are at the top of that file.

---

### 6. Daily Predictions (`daily_predictions.py`)

Once you have a trained model and `team_stats.csv`, you can generate ad-hoc totals:

```bash
python3 daily_predictions.py --games "Los Angeles Lakers@Golden State Warriors" "Boston Celtics@Brooklyn Nets"
```

Other ways to feed matchups:
- JSON file: create `games.json` with `[{ "visitor": "Team A", "home": "Team B", "time": "7:30 PM ET" }, ...]` and run `python3 daily_predictions.py --schedule-file games.json`.
- Use the defaults (script prints two sample games) if you just want to test connectivity.

The script prints results to the console and writes `daily_predictions.csv`.

For convenience, add an alias to your shell profile (macOS example):

```bash
echo 'alias nba="cd ~/nba-predictor && source venv/bin/activate && python3 /workspace/daily_predictions.py --games \"Lakers@Warriors\""' >> ~/.zshrc
source ~/.zshrc
```

Adjust the paths or matchup list to taste.

---

### 7. Visual Dashboard (`dashboard.py`)

After training, run:

```bash
python3 dashboard.py
```

If real predictions are available, you’ll see actual diagnostics (recent accuracy, error distribution, summary stats). Otherwise, the dashboard displays sample data so you can verify matplotlib/seaborn are working.

---

### 8. Troubleshooting Cheatsheet

- **SSL errors**: `pip install --upgrade certifi`
- **No GUI on macOS**: `brew install python-tk`
- **Virtualenv won’t activate**: double-check `source venv/bin/activate` inside the folder where you created the environment.
- **Permission denied**: `chmod +x *.py` to ensure scripts are executable.
- **Missing model/stats**: run `nba_predictor.py` again; `daily_predictions.py` and `dashboard.py` depend on its outputs.

Grab a coffee during the initial data pull (2–3 minutes) and you’ll be ready to iterate. Let me know how the first run goes!
