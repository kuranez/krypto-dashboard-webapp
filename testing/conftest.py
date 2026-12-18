"""
Pytest configuration for testing directory.
"""
import sys
from pathlib import Path

# Add the web root directory to Python path so `app` and `components` resolve cleanly
project_root = Path(__file__).parent.parent
web_dir = project_root / 'web'
if str(web_dir) not in sys.path:
    sys.path.insert(0, str(web_dir))
