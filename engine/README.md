# Trading engine (read-only vendor)

This folder holds an unmodified copy of
[Jakeschincariol/day-trader-skill](https://github.com/Jakeschincariol/day-trader-skill).

- **Pinned commit:** see `../ENGINE_SHA.txt`
- **Do not** change setup rules, indicators, sizing math, risk checks, or Time Machine logic.
- TraderOS wraps these scripts from `apps/api` via a ToolRunner.
- Runtime workspace for JSON I/O lives at the repo root: `../trader/`

## Refresh upstream

```bash
cd "$(git rev-parse --show-toplevel)"
rm -rf engine/day-trader-skill
git clone https://github.com/Jakeschincariol/day-trader-skill.git engine/day-trader-skill
# optionally: git -C engine/day-trader-skill checkout <sha>
git -C engine/day-trader-skill rev-parse HEAD > /tmp/sha
# update ENGINE_SHA.txt, then remove nested .git if vendoring as plain files
rm -rf engine/day-trader-skill/.git
python3 -m unittest discover -s engine/day-trader-skill/tests -v
```

## Upstream tests

```bash
python3 -m unittest discover -s engine/day-trader-skill/tests -v
```
