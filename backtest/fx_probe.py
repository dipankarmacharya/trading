import gzip, io, urllib.request
syms = "EURUSD SPX500 NAS100 US30 GER30 GER40 UK100 FRA40 JPN225 AUS200 HKG33 ESP35 EUSTX50 US2000 XAUUSD XAGUSD USOil UKOil NGAS Copper BTCUSD ETHUSD USDOLLAR".split()
for s in syms:
    ok = []
    for y, w in ((2015, 20), (2020, 10), (2026, 40)):
        url = f"https://candledata.fxcorporate.com/H1/{s}/{y}/{w}.csv.gz"
        try:
            raw = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "curl/8.5.0"}), timeout=20).read()
            n = len(gzip.decompress(raw).splitlines()); ok.append(f"{y}:{n}")
        except Exception as e: ok.append(f"{y}:{str(e)[:40]}")
    print(s, ok, flush=True)
