"""
TradeFinder Pro — Enhanced Angel One Backend
Fetches: Market quotes, Option Chain, NSE sector indices, 
         Advance/Decline breadth, FII/DII data (NSE public API),
         52-week high/low circuit stocks
"""
from flask import Flask, request, jsonify
from flask_cors import CORS
import requests, json

app = Flask(__name__)
CORS(app)

ANGEL_BASE = "https://apiconnect.angelbroking.com"
NSE_BASE   = "https://www.nseindia.com"

BASE_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json",
    "X-UserType": "USER",
    "X-SourceID": "WEB",
    "X-ClientLocalIP": "192.168.1.1",
    "X-ClientPublicIP": "103.21.58.192",
    "X-MACAddress": "fe80::216e:6507:4b90:3719",
}

NSE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
}

@app.route("/")
def home():
    return jsonify({"status": True, "message": "TradeFinder Pro API ✅"})

@app.route("/health")
def health():
    return jsonify({"status": True})

# ── Angel One Login ────────────────────────────────────────────────
@app.route("/login", methods=["POST"])
def login():
    b = request.json or {}
    headers = {**BASE_HEADERS, "X-PrivateKey": b.get("apiKey", "")}
    try:
        r = requests.post(
            f"{ANGEL_BASE}/rest/auth/angelbroking/user/v1/loginByPassword",
            headers=headers,
            json={"clientcode": b.get("clientId"), "password": b.get("password"), "totp": b.get("totp")},
            timeout=15)
        return jsonify(r.json()), r.status_code
    except Exception as e:
        return jsonify({"status": False, "message": str(e)}), 500

# ── Angel One Generic Proxy ────────────────────────────────────────
@app.route("/proxy", methods=["POST"])
def proxy():
    b = request.json or {}
    endpoint = b.get("endpoint", "")
    method   = b.get("method", "GET").upper()
    jwt      = b.get("jwt", "")
    api_key  = b.get("apiKey", "")
    payload  = b.get("payload", None)
    headers  = {**BASE_HEADERS, "Authorization": jwt, "X-PrivateKey": api_key}
    url      = f"{ANGEL_BASE}{endpoint}"
    try:
        r = requests.post(url, headers=headers, json=payload, timeout=15) if method == "POST" \
            else requests.get(url, headers=headers, timeout=15)
        return jsonify(r.json()), r.status_code
    except Exception as e:
        return jsonify({"status": False, "message": str(e)}), 500

# ── NSE Advance / Decline (all stocks) ────────────────────────────
@app.route("/nse/breadth")
def nse_breadth():
    """Returns advancing, declining, unchanged counts from NSE"""
    try:
        s = requests.Session()
        s.get(NSE_BASE, headers=NSE_HEADERS, timeout=8)   # get cookies
        r = s.get(f"{NSE_BASE}/api/equity-stockIndices?index=NIFTY%20500",
                  headers=NSE_HEADERS, timeout=10)
        data = r.json()
        stocks = data.get("data", [])
        adv = sum(1 for x in stocks if x.get("pChange", 0) > 0)
        dec = sum(1 for x in stocks if x.get("pChange", 0) < 0)
        unc = sum(1 for x in stocks if x.get("pChange", 0) == 0)
        # Top gainers and losers from real Nifty 500
        gainers = sorted([x for x in stocks if x.get("pChange",0) > 0],
                         key=lambda x: x.get("pChange",0), reverse=True)[:10]
        losers  = sorted([x for x in stocks if x.get("pChange",0) < 0],
                         key=lambda x: x.get("pChange",0))[:10]
        return jsonify({"advancing": adv, "declining": dec, "unchanged": unc,
                        "total": len(stocks), "gainers": gainers, "losers": losers})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# ── NSE Sector Indices ─────────────────────────────────────────────
@app.route("/nse/sectors")
def nse_sectors():
    """Returns all NSE sector indices with change %"""
    SECTOR_INDICES = [
        "NIFTY AUTO", "NIFTY BANK", "NIFTY ENERGY", "NIFTY FINANCIAL SERVICES",
        "NIFTY FMCG", "NIFTY IT", "NIFTY MEDIA", "NIFTY METAL",
        "NIFTY PHARMA", "NIFTY PSU BANK", "NIFTY REALTY",
        "NIFTY HEALTHCARE INDEX", "NIFTY CONSUMER DURABLES",
        "NIFTY OIL AND GAS", "NIFTY INDIA DEFENCE",
    ]
    results = []
    try:
        s = requests.Session()
        s.get(NSE_BASE, headers=NSE_HEADERS, timeout=8)
        for idx in SECTOR_INDICES:
            try:
                encoded = idx.replace(" ", "%20")
                r = s.get(f"{NSE_BASE}/api/equity-stockIndices?index={encoded}",
                          headers=NSE_HEADERS, timeout=8)
                d = r.json()
                meta = d.get("metadata", {})
                results.append({
                    "name": idx,
                    "last":    meta.get("last", 0),
                    "change":  meta.get("change", 0),
                    "pChange": meta.get("percentChange", 0),
                    "open":    meta.get("open", 0),
                    "high":    meta.get("high", 0),
                    "low":     meta.get("low", 0),
                    "advances":   d.get("advances", 0),
                    "declines":   d.get("declines", 0),
                    "unchanged":  d.get("unchanged", 0),
                })
            except:
                pass
        return jsonify({"sectors": results})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# ── NSE 52-Week High / Low / Circuit ──────────────────────────────
@app.route("/nse/extremes")
def nse_extremes():
    try:
        s = requests.Session()
        s.get(NSE_BASE, headers=NSE_HEADERS, timeout=8)
        results = {}
        for endpoint, key in [
            ("52WeekHighLow?index=securities52WeekHigh&prevDiff=10", "high52"),
            ("52WeekHighLow?index=securities52WeekLow&prevDiff=10",  "low52"),
            ("liveanalysis/gainers/allSec",  "gainers"),
            ("liveanalysis/losers/allSec",   "losers"),
        ]:
            try:
                r = s.get(f"{NSE_BASE}/api/{endpoint}", headers=NSE_HEADERS, timeout=8)
                results[key] = r.json()
            except:
                results[key] = []
        return jsonify(results)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# ── NSE FII / DII Data ─────────────────────────────────────────────
@app.route("/nse/fiidii")
def nse_fiidii():
    try:
        s = requests.Session()
        s.get(NSE_BASE, headers=NSE_HEADERS, timeout=8)
        r = s.get(f"{NSE_BASE}/api/fiidiiTradeReact", headers=NSE_HEADERS, timeout=10)
        return jsonify(r.json())
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# ── NSE Market Status ──────────────────────────────────────────────
@app.route("/nse/status")
def nse_status():
    try:
        s = requests.Session()
        s.get(NSE_BASE, headers=NSE_HEADERS, timeout=8)
        r = s.get(f"{NSE_BASE}/api/marketStatus", headers=NSE_HEADERS, timeout=8)
        return jsonify(r.json())
    except Exception as e:
        return jsonify({"error": str(e)}), 500

if __name__ == "__main__":
    print("\n" + "="*50)
    print("  TradeFinder Pro Backend — Enhanced Edition")
    print("  http://localhost:5000")
    print("="*50 + "\n")
    app.run(host="0.0.0.0", port=10000, debug=False)
