"""Write the FastAPI OpenAPI spec to openapi.json without starting a server.

Usage:
    PYTHONPATH=. python scripts/dump_openapi.py
"""

import json
from pathlib import Path

from app.main import app

Path("openapi.json").write_text(json.dumps(app.openapi(), indent=2) + "\n")
