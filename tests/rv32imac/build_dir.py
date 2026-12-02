"""Find the CXXRTL model built for the selected Tang Nano clock."""
import os
from pathlib import Path

mhz = os.environ.get("CLOCK_MHZ") or "54"
directories = {"27": "imac", "54": "imac-54"}
if mhz not in directories:
    raise SystemExit("CLOCK_MHZ must be 27 or 54")
out = Path(__file__).resolve().parents[2] / "build" / directories[mhz]
