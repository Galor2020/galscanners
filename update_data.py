"""
עדכון נתונים אוטומטי (רץ ב-GitHub Actions כל 15 דקות בשעות המסחר).
מושך מ-TradingView את המניות שעומדות בקריטריונים, ומעשיר כל אחת מ-Yahoo Finance:
קונצנזוס אנליסטים, מחירי יעד, תיאור החברה ורמות תמיכה/התנגדות מנקודות מפנה.
כותב data.json שהאתר קורא. ספריה סטנדרטית בלבד.
"""
import http.cookiejar
import json
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

TV_URL = "https://scanner.tradingview.com/america/scan"
MAX_PRICE = 50          # מעשירים מניות עד $50 כדי לכסות גם שינוי של הגבלת המחיר באתר
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}


def http_json(url, data=None, opener=None, timeout=25):
    req = urllib.request.Request(url, data=data, headers={**UA, "Content-Type": "application/json"})
    with (opener.open if opener else urllib.request.urlopen)(req, timeout=timeout) as r:
        return json.load(r)


def tv_candidates():
    cols = ["name", "close", "SMA150", "SMA200", "average_volume_30d_calc"]
    body = {"filter": [{"left": "type", "operation": "in_range", "right": ["stock", "dr"]},
                       {"left": "close", "operation": "in_range", "right": [0.5, MAX_PRICE]},
                       {"left": "exchange", "operation": "in_range", "right": ["NASDAQ", "NYSE", "AMEX"]},
                       {"left": "average_volume_30d_calc", "operation": "egreater", "right": 20000},
                       {"left": "SMA150", "operation": "nempty"}, {"left": "SMA200", "operation": "nempty"}],
            "markets": ["america"], "columns": cols, "range": [0, 20000]}
    out = []
    for it in http_json(TV_URL, json.dumps(body).encode())["data"]:
        d = dict(zip(cols, it["d"]))
        lo, hi = min(d["SMA150"], d["SMA200"]), max(d["SMA150"], d["SMA200"])
        if lo * 0.97 <= d["close"] <= hi * 1.03:   # בין הממוצעים, עם מרווח 3%
            out.append((it["s"], d["name"]))
    return out


class Yahoo:
    def __init__(self):
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.op.addheaders = list(UA.items())
        try:
            self.op.open("https://fc.yahoo.com", timeout=10)
        except Exception:
            pass
        self.crumb = self.op.open("https://query1.finance.yahoo.com/v1/test/getcrumb", timeout=10).read().decode()

    def summary(self, t):
        url = (f"https://query2.finance.yahoo.com/v10/finance/quoteSummary/{t}"
               f"?modules=assetProfile,financialData,upgradeDowngradeHistory&crumb={self.crumb}")
        res = http_json(url, opener=self.op)["quoteSummary"]["result"][0]
        ap, fd = res.get("assetProfile", {}), res.get("financialData", {})
        raw = lambda k: (fd.get(k) or {}).get("raw")
        # ההמלצה האחרונה של כל בית השקעות ב-12 החודשים האחרונים
        cutoff, seen, firms = time.time() - 365 * 86400, set(), []
        for h in (res.get("upgradeDowngradeHistory") or {}).get("history", []):
            if h.get("epochGradeDate", 0) < cutoff or h.get("firm") in seen:
                continue
            seen.add(h.get("firm"))
            firms.append({"firm": h.get("firm"), "grade": h.get("toGrade"), "from": h.get("fromGrade"),
                          "action": h.get("action"), "date": h.get("epochGradeDate"),
                          "pt": h.get("currentPriceTarget") or None, "pt_prev": h.get("priorPriceTarget") or None})
            if len(firms) >= 20:
                break
        return {"firms": firms,"summary": ap.get("longBusinessSummary"), "website": ap.get("website"),
                "employees": ap.get("fullTimeEmployees"), "country": ap.get("country"),
                "rec_key": fd.get("recommendationKey"), "rec_mean": raw("recommendationMean"),
                "analysts": raw("numberOfAnalystOpinions"),
                "pt_mean": raw("targetMeanPrice"), "pt_high": raw("targetHighPrice"), "pt_low": raw("targetLowPrice")}

    def history(self, t):
        r = http_json(f"https://query1.finance.yahoo.com/v8/finance/chart/{t}?range=1y&interval=1d", opener=self.op)
        q = r["chart"]["result"][0]["indicators"]["quote"][0]
        return [(h, l, c) for h, l, c in zip(q["high"], q["low"], q["close"]) if None not in (h, l, c)]


def swing_levels(bars, w=5, merge=0.02):
    """תמיכות/התנגדויות: שיאים ושפלים מקומיים בשנה האחרונה, מקובצים לאזורים של 2%."""
    if len(bars) < 2 * w + 1:
        return [], []
    price = bars[-1][2]
    pts = []
    for i in range(w, len(bars) - w):
        win = bars[i - w:i + w + 1]
        if bars[i][0] == max(b[0] for b in win):
            pts.append(bars[i][0])
        if bars[i][1] == min(b[1] for b in win):
            pts.append(bars[i][1])
    zones = []
    for p in sorted(pts):
        if zones and p <= zones[-1][0] * (1 + merge):
            n = zones[-1][1] + 1
            zones[-1] = ((zones[-1][0] * zones[-1][1] + p) / n, n)
        else:
            zones.append((p, 1))
    sup = sorted([z for z in zones if z[0] < price], key=lambda z: -z[0])[:4]
    res = sorted([z for z in zones if z[0] > price], key=lambda z: z[0])[:4]
    f = lambda zs: [{"price": round(z[0], 4), "touches": z[1]} for z in zs]
    return f(sup), f(res)


def enrich(y, sym, ticker):
    t = ticker.replace(".", "-")
    out = {}
    for attempt in range(2):
        try:
            out.update(y.summary(t))
            break
        except Exception:
            time.sleep(1.5)
    try:
        out["supports"], out["resistances"] = swing_levels(y.history(t))
    except Exception:
        pass
    return sym, out


def main():
    cands = tv_candidates()
    print(f"{len(cands)} candidates")
    y = Yahoo()
    with ThreadPoolExecutor(6) as ex:
        results = dict(r for r in ex.map(lambda c: enrich(y, *c), cands) if r[1])
    data = {"updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "count": len(results), "stocks": results}
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(f"wrote data.json with {len(results)} stocks")


if __name__ == "__main__":
    main()
