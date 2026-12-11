import os
import re
import sqlite3
import sys
from pathlib import Path

DEFAULT_CONV_ID = ""  # Optional: hard-code an ID here

conv_id = os.environ.get("CONV_ID") or DEFAULT_CONV_ID
if not conv_id:
    sys.exit("Error: Set the CONV_ID environment variable or DEFAULT_CONV_ID in the script.")

db_path = Path.home() / ".gemini/antigravity/conversations" / f"{conv_id}.db"
if not db_path.exists():
    sys.exit(f"Error: Database not found at {db_path}")

out_path = Path(f"{conv_id}.md")

conn = sqlite3.connect(db_path)
rows = conn.execute("SELECT idx, step_type, step_payload FROM steps ORDER BY idx").fetchall()

lines = [f"# Conversation {conv_id}\n"]
for idx, step_type, payload in rows:
    if not payload:
        continue
    text = payload.decode("utf-8", errors="ignore")
    chunks = [c.strip() for c in re.findall(r"[ -~\n\t]{8,}", text)]
    if chunks:
        lines.append(f"## Step {idx} (type {step_type})\n")
        lines.append("\n\n".join(chunks) + "\n")

out_path.write_text("\n".join(lines), encoding="utf-8")
print(f"Wrote {out_path}")
