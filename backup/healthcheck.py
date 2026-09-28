import os
import sys
import time
from pathlib import Path

heartbeat = Path("/backups/.last-success")
max_age = int(os.environ.get("BACKUP_MAX_AGE_SECONDS", "7200"))
fresh = heartbeat.exists() and time.time() - int(heartbeat.read_text()) < max_age
sys.exit(0 if fresh else 1)
