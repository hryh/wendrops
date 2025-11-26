#!/usr/bin/env python3
"""
NBA game total predictor.

This script downloads historical NBA game data from Basketball Reference,
engineers rolling team features, trains a regression model, and saves both
diagnostic artifacts and lightweight assets (model + team stats) that the
companion scripts rely on.
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from typing import List, Optional, Tuple

import joblib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import requests
import seaborn as sns
from bs4 import BeautifulSoup  # noqa: F401  # kept for users who prefer manual parsing
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split


BASE_URL = "https://www.basketball-reference.com/leagues"
REGULAR_SEASON_MONTHS = [
    "october",
    "november",
    "december",
    "january",
    "february",
    "march",
    "april",
]
PLAYOFF_MONTHS = ["may", "june"]
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    )
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Train NBA totals model.")
    parser.add_argument(
        "--start-season",
        type=int,
        default=2022,
        help="First season to include (e.g. 2021 for 2020-21 season).",
    )
    parser.add_argument(
        "--end-season",
        type=int,
        default=2024,
        help="Last season to include (inclusive).",
    )
    parser.add_argument(
        "--include-playoffs",
        action="store_true",
        help="Also fetch May/June games (playoffs).",
    )
    parser.add_argument(
        "--pause",
        type=float,
        default=1.0,
        help="Seconds to pause between HTTP requests.",
    )
    parser.add_argument(
        "--no-plots",
        action="store_true",
        help="Skip displaying matplotlib figures (still saves PNG files).",
    )
    parser.add_argument(
        "--limit-months",
        type=int,
        default=None,
        help="Fetch only the first N months per season (useful for testing).",
    )
    return parser.parse_args()


class NBADataCollector:
    def __init__(
        self,
        start_season: int,
        end_season: int,
        pause: float = 1.0,
        include_playoffs: bool = False,
        limit_months: Optional[int] = None,
    ) -> None:
        if end_season < start_season:
            raise ValueError("end_season must be >= start_season")

        self.start_season = start_season
        self.end_season = end_season
        self.pause = pause
        self.include_playoffs = include_playoffs
        self.limit_months = limit_months

        self.months = REGULAR_SEASON_MONTHS.copy()
        if include_playoffs:
            self.months += PLAYOFF_MONTHS

        if self.limit_months:
            self.months = self.months[: self.limit_months]

    def _build_url(self, season: int, month: str) -> str:
        return f"{BASE_URL}/NBA_{season}_games-{month}.html"

    def _fetch_month(self, season: int, month: str) -> pd.DataFrame:
        url = self._build_url(season, month)
        logging.info("Fetching %s %s...", season, month.title())
        response = requests.get(url, headers=HEADERS, timeout=30)
        if response.status_code != 200:
            logging.warning("Unable to reach %s (status %s)", url, response.status_code)
            return pd.DataFrame()

        tables = pd.read_html(response.text, attrs={"id": "schedule"})
        if not tables:
            logging.warning("No schedule table found for %s %s", season, month)
            return pd.DataFrame()

        df = tables[0]
        df = df[df["Date"].notna()]
        df = df[~df["Date"].str.contains("Playoffs", na=False)]
        df = df[df["PTS"].notna() & df["PTS.1"].notna()]

        rename_map = {
            "Date": "date",
            "Start (ET)": "start_time",
            "Visitor/Neutral": "visitor_team",
            "PTS": "visitor_pts",
            "Home/Neutral": "home_team",
            "PTS.1": "home_pts",
            "Unnamed: 7": "boxscore",
            "Unnamed: 8": "overtime",
            "Unnamed: 9": "attendance",
            "Notes": "notes",
        }
        df = df.rename(columns=rename_map)
        df["season"] = season
        df["month"] = month
        df["date"] = pd.to_datetime(df["date"])
        numeric_cols = ["visitor_pts", "home_pts"]
        for col in numeric_cols:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        df = df.dropna(subset=numeric_cols)
        return df

    def collect(self) -> pd.DataFrame:
        frames: List[pd.DataFrame] = []
        for season in range(self.start_season, self.end_season + 1):
            for month in self.months:
                month_df = self._fetch_month(season, month)
                if not month_df.empty:
                    frames.append(month_df)
                time.sleep(self.pause)

        if not frames:
            raise RuntimeError("No game data collected. Check network connectivity.")

        df = pd.concat(frames, ignore_index=True)
        df = df.sort_values("date").reset_index(drop=True)
        df["game_id"] = np.arange(len(df))
        df["total_points"] = df["visitor_pts"] + df["home_pts"]
        logging.info(
            "Collected %s games spanning %s seasons.",
            len(df),
            df["season"].nunique(),
        )
        return df


def _long_team_frame(games: pd.DataFrame) -> pd.DataFrame:
    visitor = pd.DataFrame(
        {
            "game_id": games["game_id"],
            "date": games["date"],
            "team": games["visitor_team"],
            "opponent": games["home_team"],
            "points_for": games["visitor_pts"],
            "points_against": games["home_pts"],
            "is_home": False,
            "season": games["season"],
        }
    )
    home = pd.DataFrame(
        {
            "game_id": games["game_id"],
            "date": games["date"],
            "team": games["home_team"],
            "opponent": games["visitor_team"],
            "points_for": games["home_pts"],
            "points_against": games["visitor_pts"],
            "is_home": True,
            "season": games["season"],
        }
    )
    long_df = pd.concat([visitor, home], ignore_index=True)
    long_df = long_df.sort_values(["team", "date"]).reset_index(drop=True)
    long_df["margin"] = long_df["points_for"] - long_df["points_against"]
    return long_df


def engineer_features(games: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame]:
    long_df = _long_team_frame(games)
    group = long_df.groupby("team", group_keys=False)

    shifted_pf = group["points_for"].shift(1)
    shifted_pa = group["points_against"].shift(1)
    shifted_margin = group["margin"].shift(1)

    long_df["avg_pts_for_5"] = shifted_pf.rolling(5, min_periods=1).mean()
    long_df["avg_pts_against_5"] = shifted_pa.rolling(5, min_periods=1).mean()
    long_df["avg_margin_5"] = shifted_margin.rolling(5, min_periods=1).mean()
    long_df["win_rate_5"] = (
        (shifted_margin > 0).rolling(5, min_periods=1).mean()
    )
    long_df["last_game_diff"] = shifted_margin
    long_df["season_game_number"] = group.cumcount()
    long_df["rest_days"] = (long_df["date"] - group["date"].shift(1)).dt.days
    long_df["rest_days"] = long_df["rest_days"].fillna(3).clip(lower=0)
    long_df["is_back_to_back"] = (long_df["rest_days"] <= 1).astype(int)
    long_df["rolling_std_pts_for"] = shifted_pf.rolling(5, min_periods=1).std()

    engineered_cols = [
        "avg_pts_for_5",
        "avg_pts_against_5",
        "avg_margin_5",
        "rolling_std_pts_for",
        "win_rate_5",
        "last_game_diff",
        "season_game_number",
        "rest_days",
        "is_back_to_back",
    ]

    long_features = long_df[["game_id", "is_home"] + engineered_cols].copy()

    visitor_feats = (
        long_features[long_features["is_home"] == 0]
        .drop(columns=["is_home"])
        .set_index("game_id")
        .add_prefix("visitor_")
    )
    home_feats = (
        long_features[long_features["is_home"] == 1]
        .drop(columns=["is_home"])
        .set_index("game_id")
        .add_prefix("home_")
    )

    model_df = (
        games.set_index("game_id")
        .join(visitor_feats)
        .join(home_feats)
        .reset_index()
    )

    feature_cols = sorted(
        [col for col in model_df.columns if col.startswith(("visitor_", "home_"))]
    )

    latest_team_snapshot = (
        long_df.sort_values("date")
        .drop_duplicates(["team"], keep="last")
        [["team", "date"] + engineered_cols]
    )

    return model_df, latest_team_snapshot


def train_model(model_df: pd.DataFrame, feature_cols: List[str]) -> dict:
    data = model_df.dropna(subset=feature_cols + ["total_points"]).copy()
    if data.empty:
        raise RuntimeError("Not enough engineered rows to train the model.")

    X = data[feature_cols]
    y = data["total_points"]

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42
    )

    model = RandomForestRegressor(
        n_estimators=400,
        max_depth=None,
        min_samples_leaf=2,
        random_state=42,
        n_jobs=-1,
    )
    model.fit(X_train, y_train)

    train_pred = model.predict(X_train)
    test_pred = model.predict(X_test)

    metrics = {
        "train_mae": mean_absolute_error(y_train, train_pred),
        "test_mae": mean_absolute_error(y_test, test_pred),
        "test_rmse": mean_squared_error(y_test, test_pred, squared=False),
        "test_r2": r2_score(y_test, test_pred),
        "model": model,
        "X_test": X_test,
        "y_test": y_test,
        "y_pred": test_pred,
    }
    return metrics


def plot_diagnostics(y_true: pd.Series, y_pred: np.ndarray, feature_cols: List[str], model: RandomForestRegressor, show: bool) -> None:
    sns.set_theme(style="darkgrid")
    fig, axes = plt.subplots(1, 2, figsize=(12, 5))

    axes[0].scatter(y_true, y_pred, alpha=0.6)
    axes[0].plot([y_true.min(), y_true.max()], [y_true.min(), y_true.max()], "r--")
    axes[0].set_title("Predicted vs Actual Totals")
    axes[0].set_xlabel("Actual")
    axes[0].set_ylabel("Predicted")

    residuals = y_true - y_pred
    sns.histplot(residuals, bins=30, ax=axes[1], kde=True)
    axes[1].set_title("Residual Distribution")
    axes[1].set_xlabel("Actual - Predicted")

    fig.tight_layout()
    fig.savefig("model_diagnostics.png", dpi=200)
    if show:
        plt.show()
    else:
        plt.close(fig)

    importances = model.feature_importances_
    importance_df = (
        pd.DataFrame({"feature": feature_cols, "importance": importances})
        .sort_values("importance", ascending=False)
        .head(20)
    )
    plt.figure(figsize=(10, 6))
    sns.barplot(data=importance_df, x="importance", y="feature", palette="mako")
    plt.title("Top Feature Importances")
    plt.tight_layout()
    plt.savefig("feature_importances.png", dpi=200)
    if show:
        plt.show()
    else:
        plt.close()


def persist_artifacts(model: RandomForestRegressor, team_snapshot: pd.DataFrame) -> None:
    joblib.dump(model, "trained_model.pkl")
    team_snapshot.to_csv("team_stats.csv", index=False)
    logging.info("Saved model to trained_model.pkl and stats to team_stats.csv.")


def main() -> None:
    args = parse_args()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[logging.StreamHandler(sys.stdout)],
    )

    collector = NBADataCollector(
        start_season=args.start_season,
        end_season=args.end_season,
        pause=args.pause,
        include_playoffs=args.include_playoffs,
        limit_months=args.limit_months,
    )
    games = collector.collect()

    model_df, team_snapshot = engineer_features(games)
    feature_cols = sorted(
        [col for col in model_df.columns if col.startswith(("visitor_", "home_"))]
    )
    metrics = train_model(model_df, feature_cols)

    logging.info("Train MAE: %.2f", metrics["train_mae"])
    logging.info("Test  MAE: %.2f", metrics["test_mae"])
    logging.info("Test  RMSE: %.2f", metrics["test_rmse"])
    logging.info("Test   R2: %.3f", metrics["test_r2"])

    plot_diagnostics(
        metrics["y_test"],
        metrics["y_pred"],
        feature_cols,
        metrics["model"],
        show=not args.no_plots,
    )

    persist_artifacts(metrics["model"], team_snapshot)
    games.to_csv("raw_games.csv", index=False)
    model_df.to_csv("model_ready_games.csv", index=False)
    logging.info("CSV exports written (raw_games.csv, model_ready_games.csv).")


if __name__ == "__main__":
    main()
