#!/usr/bin/env python3
"""
Quick-and-dirty dashboard for monitoring the NBA totals model.
"""

from __future__ import annotations

from pathlib import Path

import joblib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns


def load_history():
    games_path = Path("model_ready_games.csv")
    model_path = Path("trained_model.pkl")
    if not (games_path.exists() and model_path.exists()):
        return None

    df = pd.read_csv(games_path)
    model = joblib.load(model_path)
    feature_cols = getattr(model, "feature_names_in_", None)
    if feature_cols is None:
        return None
    df = df.dropna(subset=feature_cols)
    if df.empty:
        return None
    df["prediction"] = model.predict(df[feature_cols])
    df["error"] = df["total_points"] - df["prediction"]
    df["date"] = pd.to_datetime(df["date"])
    return df.tail(200)


def build_fallback():
    dates = pd.date_range(end=pd.Timestamp.today(), periods=60)
    predictions = np.random.normal(220, 12, len(dates))
    actuals = predictions + np.random.normal(0, 8, len(dates))
    return pd.DataFrame({"date": dates, "total_points": actuals, "prediction": predictions}).assign(
        error=lambda d: d["total_points"] - d["prediction"]
    )


def show_dashboard():
    sns.set_theme(style="whitegrid")
    df = load_history()
    using_real_data = df is not None
    if df is None:
        df = build_fallback()
    df = df.sort_values("date").reset_index(drop=True)

    fig, axes = plt.subplots(2, 2, figsize=(15, 10))
    fig.suptitle(
        f"NBA Totals Model Dashboard ({'Actuals' if using_real_data else 'Sample Data'})",
        fontsize=16,
    )

    recent = df.tail(20)
    axes[0, 0].plot(recent["date"], recent["total_points"], label="Actual", marker="o")
    axes[0, 0].plot(recent["date"], recent["prediction"], label="Predicted", marker="o")
    axes[0, 0].set_title("Last 20 Games")
    axes[0, 0].legend()
    axes[0, 0].tick_params(axis="x", rotation=45)

    sns.histplot(df["error"], bins=25, ax=axes[0, 1], kde=True)
    axes[0, 1].axvline(0, color="red", linestyle="--")
    axes[0, 1].set_title("Error Distribution (Actual - Predicted)")

    within_10 = (df["error"].abs() <= 10).astype(int)
    rolling = within_10.rolling(10).mean()
    axes[1, 0].plot(df["date"], rolling)
    axes[1, 0].set_ylim(0, 1)
    axes[1, 0].set_title("10-Game Rolling Accuracy (within 10 pts)")
    axes[1, 0].tick_params(axis="x", rotation=45)

    summary = {
        "Games evaluated": len(df),
        "MAE": df["error"].abs().mean(),
        "RMSE": np.sqrt((df["error"] ** 2).mean()),
        "Within 5 pts": (df["error"].abs() <= 5).mean(),
        "Within 10 pts": (df["error"].abs() <= 10).mean(),
        "Best miss": df["error"].abs().min(),
        "Worst miss": df["error"].abs().max(),
    }
    summary_text = "\n".join(
        [
            f"{key:<20}: {value:>8.2f}" if isinstance(value, float) else f"{key:<20}: {value}"
            for key, value in summary.items()
        ]
    )
    axes[1, 1].axis("off")
    axes[1, 1].text(0, 0.9, "Performance Summary", fontsize=14, weight="bold")
    axes[1, 1].text(0, 0.4, summary_text, fontsize=12, family="monospace")

    plt.tight_layout()
    plt.show()


if __name__ == "__main__":
    show_dashboard()
