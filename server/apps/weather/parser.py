"""Davis WeatherLink 5.x/6.x monthly archive files (YYYY-MM.wlk).

Layout (little-endian, packed - Davis' published spec; this follows the
converter Dr Edward shared, wlk_to_csv.py):

    header : 16 B id code ("WDAT5.x") + int32 totalRecords
             + 32 x DayIndex(int16 recordsInDay, int32 startPos) = 212 bytes
    body   : fixed 88-byte records. dataType 1 = archive record,
             2/3 = daily summaries (skipped). startPos is a record index.

Each archive record is stamped with the END of its interval in the PC's
local time (the CESPAR PC runs West Africa Time, UTC+1); midnight is
written as minute 1440 of the day before. Readings are converted to UTC
and to metric units (°C, hPa, m/s, mm).
"""
import re
import struct
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

HEADER_FMT = "<16si" + "hi" * 32
HEADER_SIZE = struct.calcsize(HEADER_FMT)  # 212
REC_SIZE = 88
REC_FMT = "<BBBB" "hhhhhhhh" "Hhhh" "BB" "h" "hh" "BB" "4B" "h" "6h" "BB" "6B" "6B" "4B" "7B" "7B"
assert struct.calcsize(REC_FMT) == REC_SIZE
(I_TYPE, I_INTERVAL, _ICON, _MORE, I_TIME, I_TOUT, I_THI, I_TLO, I_TIN, I_BARO, I_HOUT, I_HIN,
 I_RAIN, I_RAINRATE, I_WIND, I_WINDHI, I_WDIR, I_WDIRHI, _WSAMP, I_SOL, _SOLHI, I_UV, _UVHI) = range(23)

# Rain collector type (high nibble of the rain field) -> mm per tip.
CLICK_MM = {0x0000: 2.54, 0x1000: 0.254, 0x2000: 0.2, 0x3000: 1.0, 0x6000: 0.1}
DASHED = (32767, -32768)
NAME_RE = re.compile(r"^(\d{4})-(\d{2})\.wlk$", re.IGNORECASE)
STATION_UTC_OFFSET = timedelta(hours=1)  # West Africa Time, no daylight saving

FIELDS = ("temp_c", "temp_hi_c", "temp_lo_c", "temp_in_c", "humidity", "humidity_in", "pressure_hpa",
          "rain_mm", "rain_rate_mm_h", "wind_ms", "gust_ms", "wind_dir_deg", "gust_dir_deg",
          "solar_wm2", "uv_index")


def month_from_filename(name):
    match = NAME_RE.match(name or "")
    if not match:
        return None
    year, month = int(match.group(1)), int(match.group(2))
    return (year, month) if 1 <= month <= 12 and year >= 2000 else None


def _ok(v):
    return None if v in DASHED else v


def _temp(raw):
    raw = _ok(raw)
    return None if raw is None else round((raw / 10.0 - 32.0) * 5.0 / 9.0, 2)


def _wind(raw):
    raw = _ok(raw)
    return None if raw is None or raw < 0 else round(raw / 10.0 * 0.44704, 2)


def _hum(raw):
    raw = _ok(raw)
    return None if raw is None or not 0 <= raw <= 1000 else raw / 10.0


def _dir(code):
    return None if code > 15 else code * 22.5


@dataclass
class ParsedMonth:
    rows: list = field(default_factory=list)
    skipped: int = 0


def parse_wlk(data, year, month):
    """bytes of one YYYY-MM.wlk -> ParsedMonth(rows=[{timestamp, interval_min, ...}])."""
    if len(data) < HEADER_SIZE:
        raise ValueError("too small to be a WeatherLink .wlk file")
    header = struct.unpack_from(HEADER_FMT, data, 0)
    if not header[0].startswith(b"WDAT5"):
        raise ValueError("not a WeatherLink 5/6 .wlk file")
    out = ParsedMonth()
    for day in range(1, 32):
        count, start = header[2 + 2 * day], header[3 + 2 * day]
        if count <= 0:
            continue
        try:
            midnight = datetime(year, month, day)
        except ValueError:
            continue
        for k in range(count):
            off = HEADER_SIZE + (start + k) * REC_SIZE
            if off + REC_SIZE > len(data):
                out.skipped += 1
                break
            r = struct.unpack_from(REC_FMT, data, off)
            if r[I_TYPE] != 1:
                continue
            if not (0 < r[I_TIME] <= 1440) or not r[I_INTERVAL]:
                out.skipped += 1
                continue
            local = midnight + timedelta(minutes=r[I_TIME])
            click = CLICK_MM.get(r[I_RAIN] & 0xF000, 0.254)
            baro = _ok(r[I_BARO])
            rate = _ok(r[I_RAINRATE])
            solar = _ok(r[I_SOL])
            out.rows.append({
                "timestamp": (local - STATION_UTC_OFFSET).replace(tzinfo=timezone.utc),
                "interval_min": r[I_INTERVAL],
                "temp_c": _temp(r[I_TOUT]),
                "temp_hi_c": _temp(r[I_THI]),
                "temp_lo_c": _temp(r[I_TLO]),
                "temp_in_c": _temp(r[I_TIN]),
                "humidity": _hum(r[I_HOUT]),
                "humidity_in": _hum(r[I_HIN]),
                "pressure_hpa": None if not baro else round(baro / 1000.0 * 33.8639, 2),
                "rain_mm": round((r[I_RAIN] & 0x0FFF) * click, 3),
                "rain_rate_mm_h": None if rate is None or rate < 0 else round(rate * click, 2),
                "wind_ms": _wind(r[I_WIND]),
                "gust_ms": _wind(r[I_WINDHI]),
                "wind_dir_deg": _dir(r[I_WDIR]),
                "gust_dir_deg": _dir(r[I_WDIRHI]),
                "solar_wm2": None if solar is None or solar < 0 else solar,
                "uv_index": None if r[I_UV] == 255 else r[I_UV] / 10.0,
            })
    return out
