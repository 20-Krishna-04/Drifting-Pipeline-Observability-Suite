"""30-day e-commerce data generator with controlled fault injection."""

from datetime import datetime, timedelta, timezone
from typing import List, Tuple
import numpy as np
import pandas as pd

CATEGORIES = ["Electronics", "Apparel", "Home", "Beauty", "Sports"]
CATEGORY_WEIGHTS = [0.30, 0.28, 0.20, 0.12, 0.10]

REGIONS = ["NA", "EU", "APAC", "LATAM"]
REGION_WEIGHTS = [0.42, 0.30, 0.20, 0.08]

PAYMENT_METHODS = ["credit_card", "debit_card", "paypal", "apple_pay"]
PAYMENT_WEIGHTS = [0.52, 0.20, 0.18, 0.10]


def generate_clean_batch(
    day: int,
    seed: int = 42,
    n_rows: int = None,
) -> pd.DataFrame:
    """Generate a single clean daily e-commerce transactions batch."""
    rng = np.random.default_rng(seed + day * 101)
    if n_rows is None:
        n_rows = int(rng.integers(1500, 2001))

    order_ids = [f"ORD-D{day:02d}-{i:05d}" for i in range(1, n_rows + 1)]
    amount_usd = np.round(rng.lognormal(mean=4.2, sigma=0.65, size=n_rows), 2)
    user_age = np.clip(np.round(rng.normal(loc=34, scale=10, size=n_rows)), 18, 78).astype(float)

    category = rng.choice(CATEGORIES, size=n_rows, p=CATEGORY_WEIGHTS)
    region = rng.choice(REGIONS, size=n_rows, p=REGION_WEIGHTS)
    payment_method = rng.choice(PAYMENT_METHODS, size=n_rows, p=PAYMENT_WEIGHTS)

    return pd.DataFrame({
        "order_id": order_ids,
        "amount_usd": amount_usd,
        "user_age": user_age,
        "category": category,
        "region": region,
        "payment_method": payment_method,
    })


def generate_30_day_chaos_batches(
    seed: int = 42,
    start_date: datetime = None,
) -> Tuple[List[pd.DataFrame], List[Tuple[int, datetime, pd.DataFrame]]]:
    """
    Generate 30 daily batches:
      - Days 1-7: Clean baseline batches
      - Days 8-30: Clean batches with controlled faults:
          * Day 10: Drop `region` column (SCHEMA_BREAK)
          * Day 15: Inject 38% NaN into `user_age` (NULL_SPIKE)
          * Day 20: Multiply `amount_usd` by 83 (USD -> INR shift, FEATURE_DRIFT)
          * Day 25: Drop batch volume to 350 rows (VOLUME_ANOMALY)
          * Day 28: Shift `category` heavily toward Electronics (FEATURE_DRIFT)

    Returns (baseline_dfs, monitored_runs) where monitored_runs is a list of (day, timestamp, df).
    """
    if start_date is None:
        start_date = datetime.now(timezone.utc) - timedelta(days=30)

    baseline_dfs: List[pd.DataFrame] = []
    monitored_runs: List[Tuple[int, datetime, pd.DataFrame]] = []

    for day in range(1, 31):
        ts = start_date + timedelta(days=day - 1)
        rng = np.random.default_rng(seed + day * 997)

        if day <= 7:
            df = generate_clean_batch(day, seed=seed)
            baseline_dfs.append(df)
            continue

        if day == 25:
            df = generate_clean_batch(day, seed=seed, n_rows=350)
        else:
            df = generate_clean_batch(day, seed=seed)

        if day == 10:
            df = df.drop(columns=["region"])
        elif day == 15:
            null_mask = rng.random(len(df)) < 0.38
            df.loc[null_mask, "user_age"] = np.nan
        elif day == 20:
            df["amount_usd"] = np.round(df["amount_usd"] * 83.0, 2)
        elif day == 28:
            df["category"] = rng.choice(
                CATEGORIES,
                size=len(df),
                p=[0.88, 0.04, 0.03, 0.03, 0.02],
            )

        monitored_runs.append((day, ts, df))

    return baseline_dfs, monitored_runs
