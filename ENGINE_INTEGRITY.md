# Engine integrity report

**Date:** 2026-11-02  
**Pinned SHA (`ENGINE_SHA.txt`):** `3d0f4ef6986f4984b7c6bd46f7ff4f87744c3abd`  
**Upstream:** https://github.com/Jakeschincariol/day-trader-skill

## Method

1. Read commit from `ENGINE_SHA.txt`.
2. Downloaded GitHub zip for that exact commit (`codeload.github.com/.../zip/<sha>`).
3. Byte-compared every file against local `engine/day-trader-skill/` (85 files).
4. Computed identical content-tree SHA-256 for local and remote trees.

## Result

| Check | Result |
| --- | --- |
| Remote file count | 85 |
| Local file count | 85 |
| Missing locally | 0 |
| Extra locally | 0 |
| Content mismatches | 0 |
| Content-tree SHA-256 | `919a9cf35de41c41404ba65e0dd186bd295b53a688749a68e75ef5c684e4e248` |
| **Integrity** | **OK — vendored engine matches pinned commit bit-for-bit** |

## Upstream offline tests (same date)

```text
python3 -m unittest discover -s tests -v
Ran 315 tests in ~29s
OK
```

## Policy

- Do not edit algorithms under `engine/day-trader-skill/`.
- Refresh only by re-vendoring a chosen upstream SHA and updating `ENGINE_SHA.txt` + this report.

## Step 4 note

A temporary “hash mismatch” during Step 3 wrap-up was caused by using the wrong tree-hash algorithm (hashing raw bytes instead of `len + sha256(content)`). Re-verification with the method above still **PASS**es. See [`ENGINE_HASH_INVESTIGATION.md`](./ENGINE_HASH_INVESTIGATION.md).
