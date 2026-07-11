import os
import glob
import re

print("Searching for Run 13 / J32 / Math...")

for filepath in glob.glob("*.log") + glob.glob("*.txt"):
    try:
        with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
            for i, line in enumerate(f):
                if "Run 13" in line or "Run #13" in line or ("Run" in line and "13" in line and "Phase" in line):
                    print(f"[{filepath}:{i}] {line.strip()}")
    except Exception as e:
        pass
