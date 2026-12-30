import os, time, json, requests
BASE="https://www.genrank.com/api/v2"
key=(os.environ.get("GENRANK_API_KEY") or "").strip()
s=requests.Session(); s.headers.update({"Accept":"application/json","User-Agent":"night-pharmacy-shutter/0.1 (GenRank API v2 probe)"})
def g(path, params=None):
    r=s.get(f"{BASE}/{path}", params=params, timeout=30, headers={"Authorization":f"Bearer {key}"})
    print(path, params, "->", r.status_code, r.text[:200].replace("\n"," "))
    return r
for params in [{"language":"ko","limit":5},{"language":"ko","limit":5,"q":"약국"},{"language":"ko","limit":5,"search":"약국"},{"language":"ko","limit":5,"query":"약국"}]:
    g("questions", params); time.sleep(2)
g("questions/search", {"language":"ko","q":"약국"}); time.sleep(2)
g("search", {"language":"ko","q":"약국"}); time.sleep(2)
g("categories/products-health-otc/rankings", {"language":"ko","limit":20}); time.sleep(2)
g("categories/products-health-otc/matrix", {"language":"ko","limit":5})
