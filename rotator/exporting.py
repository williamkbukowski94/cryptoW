"""Explicit UTC date range parsing for complete AI exports."""
from datetime import datetime,timezone,timedelta


def parse_bound(value,end=False):
    if not value or not value.strip():return None
    text=value.strip();stamp=datetime.fromisoformat(text.replace('Z','+00:00'))
    if stamp.tzinfo is None:stamp=stamp.replace(tzinfo=timezone.utc)
    if end and len(text)==10:stamp+=timedelta(days=1,microseconds=-1)
    return stamp.timestamp()
