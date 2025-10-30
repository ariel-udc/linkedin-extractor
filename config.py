import os
import random
import time
from datetime import datetime

LOGIN_URL = "https://www.linkedin.com/login"
CONNECTIONS_URL = "https://www.linkedin.com/mynetwork/invite-connect/connections/"

WAIT_TIMEOUT = 10
SCROLL_PAUSE_TIME = 5
MAX_SCROLL_ATTEMPTS = 10

# Checkpoint settings
CHECKPOINT_INTERVAL = 5  # Save checkpoint every N pages
CHECKPOINT_DIR = "checkpoints"

# Error retry settings
MAX_PAGE_RETRIES = 3
RETRY_BACKOFF_BASE = 2  # seconds

def random_sleep(min_seconds=2, max_seconds=5):
    """Sleep for a random amount of time between min and max seconds to appear more human-like"""
    delay = random.uniform(min_seconds, max_seconds)
    time.sleep(delay)
    return delay

def get_output_filename():
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"connections_{timestamp}.json"

FIREFOX_OPTIONS = [
    "--no-sandbox",
    "--disable-dev-shm-usage",
    "--disable-extensions",
    "--disable-gpu"
]