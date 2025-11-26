#!/usr/bin/env python3
"""
Lightweight helper that loads the trained totals model and produces
predictions for a set of matchups.

Examples
--------
python daily_predictions.py --games "Lakers@Warriors" "Celtics@Nets"
python daily_predictions.py --schedule-file todays_games.json
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import joblib
import pandas as pd


DEFAULT_GAMES = [
    {"visitor": "Los Angeles Lakers", "home": "Golden State Warriors"},
    {"visitor": "Boston Celtics", "home": "Brooklyn Nets"},
]


@dataclass
class GameRequest:
    visitor: str
    home: str
    tipoff: Optional[str] = None


class DailyNBAPredictor:
    def __init__(
        self,
        model_path: Path = Path("trained_model.pkl"),
        stats_path: Path = Path("team_stats.csv"),
    ) -> None:
        self.model_path = model_path
        self.stats_path = stats_path
        self.model = None
        self.team_stats = None
        self.feature_names: List[str] = []

    def load_assets(self) -> None:
        if not self.model_path.exists():
            raise FileNotFoundError(
                f"{self.model_path} not found. Run nba_predictor.py first."
            )
        if not self.stats_path.exists():
            raise FileNotFoundError(
                f"{self.stats_path} not found. Run nba_predictor.py first."
            )

        self.model = joblib.load(self.model_path)
        self.team_stats = pd.read_csv(self.stats_path)
        self.feature_names = list(getattr(self.model, "feature_names_in_", []))
        if not self.feature_names:
            raise ValueError(
                "Model does not expose feature_names_in_. "
                "Ensure you trained it with scikit-learn >=1.0."
            )

    def _lookup_team(self, name: str) -> Optional[pd.Series]:
        match = self.team_stats[self.team_stats["team"].str.lower() == name.lower()]
        if match.empty:
            return None
        return match.iloc[0]

    def _build_feature_row(self, visitor: str, home: str) -> Optional[Dict[str, float]]:
        visitor_stats = self._lookup_team(visitor)
        home_stats = self._lookup_team(home)
        if visitor_stats is None or home_stats is None:
            missing = visitor if visitor_stats is None else home
            print(f"⚠️  Missing stats for {missing}. Skipping matchup.")
            return None

        stat_cols = [
            col
            for col in self.team_stats.columns
            if col not in {"team", "date"}
        ]
        feature_row: Dict[str, float] = {}
        for col in stat_cols:
            feature_row[f"visitor_{col}"] = float(visitor_stats[col])
            feature_row[f"home_{col}"] = float(home_stats[col])

        missing_features = [f for f in self.feature_names if f not in feature_row]
        if missing_features:
            raise ValueError(
                "Feature mismatch. Missing: "
                + ", ".join(missing_features[:5])
                + ("..." if len(missing_features) > 5 else "")
            )
        return feature_row

    def predict_games(self, games: List[GameRequest]) -> pd.DataFrame:
        rows = []
        for game in games:
            features = self._build_feature_row(game.visitor, game.home)
            if not features:
                continue
            ordered = [features[name] for name in self.feature_names]
            predicted_total = float(self.model.predict([ordered])[0])
            rows.append(
                {
                    "visitor": game.visitor,
                    "home": game.home,
                    "tipoff": game.tipoff or "TBD",
                    "predicted_total": round(predicted_total, 1),
                }
            )
        return pd.DataFrame(rows)


def parse_cli_games(pairs: List[str]) -> List[GameRequest]:
    games: List[GameRequest] = []
    for pair in pairs:
        if "@" not in pair:
            raise ValueError(f"Invalid matchup format: {pair}. Expected Visitor@Home.")
        visitor, home = pair.split("@", 1)
        games.append(GameRequest(visitor.strip(), home.strip()))
    return games


def load_schedule_from_file(path: Path) -> List[GameRequest]:
    if not path.exists():
        raise FileNotFoundError(path)
    data = json.loads(path.read_text())
    games = []
    for item in data:
        games.append(
            GameRequest(
                visitor=item["visitor"],
                home=item["home"],
                tipoff=item.get("time"),
            )
        )
    return games


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate daily NBA totals.")
    parser.add_argument(
        "--games",
        nargs="+",
        help='Matchups in "Visitor@Home" form. Overrides --schedule-file.',
    )
    parser.add_argument(
        "--schedule-file",
        type=Path,
        help="Optional JSON file with [{'visitor': ..., 'home': ..., 'time': ...}, ...].",
    )
    parser.add_argument(
        "--model-path",
        type=Path,
        default=Path("trained_model.pkl"),
        help="Path to trained model.",
    )
    parser.add_argument(
        "--stats-path",
        type=Path,
        default=Path("team_stats.csv"),
        help="Path to engineered team stats.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    predictor = DailyNBAPredictor(args.model_path, args.stats_path)
    predictor.load_assets()

    if args.games:
        games = parse_cli_games(args.games)
    elif args.schedule_file:
        games = load_schedule_from_file(args.schedule_file)
    else:
        games = [
            GameRequest(**game, tipoff="Sample only")
            for game in DEFAULT_GAMES
        ]

    results = predictor.predict_games(games)
    if results.empty:
        print("No predictions generated. Check logs above.")
        return

    today = datetime.now().strftime("%B %d, %Y")
    print(f"\n🏀 NBA Predictions for {today}")
    print("=" * 50)
    for _, row in results.iterrows():
        print(f"{row.visitor} @ {row.home} ({row.tipoff})")
        print(f"Predicted Total: {row.predicted_total}\n")

    out_path = Path("daily_predictions.csv")
    results.to_csv(out_path, index=False)
    print(f"Saved {len(results)} predictions to {out_path.resolve()}")


if __name__ == "__main__":
    main()
