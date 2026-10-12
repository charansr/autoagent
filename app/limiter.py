from slowapi import Limiter
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)

# Shared with GET /quota, which reads the same bucket back.
ANALYZE_LIMIT = "10/hour"
