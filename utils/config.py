from pathlib import Path
import os

# Paths
ROOT_DIR      = Path(__file__).parent.parent
DATA_DIR      = ROOT_DIR / ".data"
LOG_DIR       = ROOT_DIR / ".log"
SECA_TOOL_DIR = ROOT_DIR / "seca_tool"

"""Create necessary directories if they don't exist."""
DATA_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)

# File paths
# CONFIG_FILE         = os.path.join(DATA_DIR, "fdoip_config.json")
MESSAGE_FILE        = os.path.join(DATA_DIR, "fdoip_messages.json")
DEVICES_CONFIG_FILE = os.path.join(DATA_DIR, "fdoip_devices.json")
AUTOMATION_FILE     = os.path.join(DATA_DIR, "automation.json")

# UI Configuration
PERIODIC_SEND_STEP_MS = 10  # Step for periodic send time adjustment (ms)

# Message table column widths (px)
COL_WIDTH_SEND_BTN       = 45
COL_WIDTH_SEQ_CHECK      = 40
COL_WIDTH_NAME           = 150
COL_WIDTH_PERIODIC_CHECK = 50
COL_WIDTH_PERIOD_SPIN    = 85

# Default timeout for test response (milliseconds)
DEFAULT_TEST_TIMEOUT_MS = 5000