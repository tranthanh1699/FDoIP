from pathlib import Path

# Paths
ROOT_DIR = Path(__file__).parent.parent
DATA_DIR = ROOT_DIR / ".data"
LOG_DIR  = ROOT_DIR / ".log"
SECA_TOOL_DIR = ROOT_DIR / "seca_tool"

"""Create necessary directories if they don't exist."""
DATA_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)