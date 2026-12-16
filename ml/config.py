"""Settings for the baselines. Values come from the Day 2 design doc."""

import os
from pathlib import Path

SLOT_MIN = 15  # one reading every 15 minutes
HORIZON_MIN = int(os.getenv("ML_HORIZON_MIN", 60))
if HORIZON_MIN % SLOT_MIN:
    raise ValueError("ML_HORIZON_MIN must be a multiple of 15")
STEPS = HORIZON_MIN // SLOT_MIN  # 60 min = 4 slots

TZ = "Africa/Cairo"  # hour-of-day is read in local time

# TODO: confirm the real schema/table name once silver is built (DE2).
TRAFFIC_TABLE = os.getenv("ML_TRAFFIC_TABLE", "gold.fact_traffic_15m")

# Time split: test = the last min(TEST_DAYS, TEST_FRAC of the data's time span).
# With ~14 days that is 2 days (as in the design doc); with 1-2 days it shrinks
# so there is still something to train the historical average on.
TEST_DAYS = 2
TEST_FRAC = 0.25

# Historical average uses (street, hour); once there are enough days it
# switches to (street, weekday, hour).
MIN_DAYS_FOR_DOW = 14

# Quality filters. None/False = off until we pick cut-offs from the real
# distributions (design doc, open point 6). Filtered readings become "missing".
MIN_CONFIDENCE = None
MAX_LAG_MINUTES = None
DROP_ROAD_CLOSURE = False

OUT_DIR = Path(__file__).parent / "out"
