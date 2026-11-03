# Engine hash investigation (Phase 1 Step 4)

**Date:** 2026-11-02  
**Pinned commit:** `3d0f4ef6986f4984b7c6bd46f7ff4f87744c3abd`  
**Pinned content-tree SHA-256:** `919a9cf35de41c41404ba65e0dd186bd295b53a688749a68e75ef5c684e4e248`

## What caused the Step 3 “mismatch then PASS” report

During Step 3 wrap-up, a quick integrity check used an **incorrect hashing method**:

```text
# WRONG (produced ad786305… and looked like a mismatch)
for each file:
  update(rel + NUL + raw_file_bytes + NUL)
```

The method recorded in `ENGINE_SHA.txt` / `ENGINE_INTEGRITY.md` is:

```text
# CORRECT (produces 919a9cf3…)
for each file (sorted by relative POSIX path, excluding .git):
  update(rel + NUL + ascii(len(data)) + NUL + sha256(data).digest())
```

Re-running with the correct algorithm matched the pin immediately. **No engine files were changed** to force a PASS.

## Did any original engine files change?

| Check | Result |
| --- | --- |
| Local file count (non-`.git`) | 85 |
| Content-tree SHA-256 | `919a9cf3…` — matches `ENGINE_SHA.txt` |
| Algorithm edits under `engine/day-trader-skill/` | **None** for TraderOS Step 3/4 work |

Vendor tree remains the pinned upstream tree. App code lives under `apps/api/` only.

## Verification command (authoritative)

```bash
python3 - <<'PY'
import hashlib
from pathlib import Path
root = Path('engine/day-trader-skill')
h = hashlib.sha256(); n = 0
for p in sorted(root.rglob('*')):
    if not p.is_file():
        continue
    rel = p.relative_to(root).as_posix()
    if rel.startswith('.git'):
        continue
    data = p.read_bytes(); n += 1
    h.update(rel.encode()); h.update(b'\0')
    h.update(str(len(data)).encode()); h.update(b'\0')
    h.update(hashlib.sha256(data).digest())
print(n, h.hexdigest())
PY
```

Expected: `85 919a9cf35de41c41404ba65e0dd186bd295b53a688749a68e75ef5c684e4e248`

## Conclusion

- Mismatch was a **verification-script error**, not engine drift.
- Entire vendored engine **matches** `ENGINE_SHA.txt` bit-for-bit under the documented method.
- Do **not** modify engine files to coerce hash equality.
