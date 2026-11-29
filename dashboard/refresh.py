"""Build fresh dashboard data files. Run from the repo root on any branch:
   python dashboard/refresh.py  -> writes /home/claude/dash_out/{signals,positions,runs}.json and prints a summary.
Steps: sync bot code from main into the dashboard-data branch, push to trigger the replay workflow
(GitHub can reach Yahoo), read its JSON, read the signal bot's run logs, write the files."""
import json, os, re, subprocess, sys, time
R = "dipankarmacharya/trading"
OUT = "/home/claude/dash_out"; os.makedirs(OUT, exist_ok=True)
def sh(cmd, check=True):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if check and r.returncode: sys.exit(f"FAILED: {cmd}\n{r.stdout}\n{r.stderr}")
    return r.stdout
sh("git fetch -q origin +refs/heads/main:refs/remotes/origin/main +refs/heads/dashboard-data:refs/remotes/origin/dashboard-data")
sh("git checkout -q -B dashboard-data origin/dashboard-data")
sh("git checkout origin/main -- signals/")
sh("git add -A signals && git -c user.name=dashboard-refresh -c user.email=noreply@example.com commit -q --allow-empty -m 'Dashboard refresh'")
sh("git -c push.negotiate=true push -q origin dashboard-data")
head = sh("git rev-parse HEAD").strip()
run_id = None
for _ in range(60):
    time.sleep(15)
    js = json.loads(sh(f"gh run list -R {R} -w dashboard.yml -b dashboard-data -L 5 --json databaseId,headSha,status,conclusion"))
    mine = [r for r in js if r["headSha"] == head]
    if mine and mine[0]["status"] == "completed":
        if mine[0]["conclusion"] != "success": sys.exit(f"Replay run failed: {mine[0]['databaseId']}")
        run_id = mine[0]["databaseId"]; break
if not run_id: sys.exit("Replay run did not finish in 15 minutes")
log = sh(f"gh run view {run_id} -R {R} --log")
lines = [re.sub(r"^[^\t]*\t[^\t]*\t\S+ ", "", l) for l in log.splitlines()]
H = json.loads("".join(l[len("JSON_PART "):] for l in lines if l.startswith("JSON_PART ")))
name_map = {"RSI(2) pullback": "rsi2", "Keltner (Davey)": "keltner", "Keltner DAX": "keltner_dax", "Double-5": "d5", "Turn of the Month": "tom", "Turnaround Tuesday": "tt", "Turnaround Tuesday DAX": "tt_dax",
            "Sharp drop (1-day)": "drop", "Bitcoin trend": "btc", "USDJPY morning breakout": "usdjpy"}
sig = [dict(strategy_id=name_map[e["strategy"]], strategy=e["strategy"], market=e["market"], date=e["date"], action=e["action"],
            kind="entry" if e["action"].startswith(("BUY", "ENTER")) else "exit", detail=e["detail"]) for e in H["events"]]
desc = {"flat": "No position", "new": "New signal", "open": "Holding", "signal": "Signal — trade next session", "sell": "Sell at next open",
        "cash": "In cash", "long": "Holding", "daily": "Orders placed each weekday", "closed": "Trade just closed", "exit": "Close at next open",
        "stopped": "Stopped out"}
pos = []
for k, v in H["state"].items():
    st, mk = k.split("|"); note = desc.get(v["state"], v["state"])
    if v["state"] == "new" and v.get("side") == -1: note = "New SHORT signal — enter at next open"
    if v.get("entry_day"): note += f" since {v['entry_day']}"
    if "gap_pct" in v: note += f" ({v['gap_pct']:+.1f}% vs 50-day avg)"
    pos.append(dict(strategy_id=name_map[st], strategy=st, market=mk, state=v["state"],
                    active=v["state"] in ("new", "open", "signal", "sell", "long", "exit"), note=note, asof=v["asof"]))
HEAD_RE = r"^(\[TEST\] )?(USDJPY morning breakout|Turnaround Tuesday|RSI\(2\) pullback|Double-5|Keltner|Turn of the Month|Bitcoin trend|Crypto trend|Sharp drop|IBS)"
pretty = {"Keltner": "Keltner", "IBS": "IBS (since removed)", "Crypto trend": "Crypto trend (BTC+ETH)"}
runs = []
for r in json.loads(sh(f"gh run list -R {R} -w signals.yml -L 60 --json databaseId,createdAt,event,conclusion")):
    if r["conclusion"] != "success": continue
    lg = sh(f"gh run view {r['databaseId']} -R {R} --log", check=False)
    names = []
    for l in lg.splitlines():
        m = re.search(HEAD_RE, re.sub(r"^[^\t]*\t[^\t]*\t\S+ ", "", l))
        if m:
            n = pretty.get(m.group(2), m.group(2))
            if n not in names: names.append(n)
    test = "[TEST]" in lg
    trig = "Scheduled" if r["event"] == "schedule" else ("Manual test" if test else "Dispatched (auto)")
    runs.append(dict(run_id=str(r["databaseId"]), at=r["createdAt"], trigger=trig, messages=len(names),
                     strategies=" · ".join(names) if names else "Nothing to send", result="Sent" if names else "Quiet"))
for name, rows in (("signals", sig), ("positions", pos), ("runs", runs)):
    json.dump(rows, open(f"{OUT}/{name}.json", "w"), indent=1)
print(f"OK replay={run_id} signals={len(sig)} positions={len(pos)} runs={len(runs)} "
      f"scheduled_runs={sum(r['trigger']=='Scheduled' for r in runs)} latest_signal={sig[-1]['date'] if sig else None}")
