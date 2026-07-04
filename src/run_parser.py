import glob, re, os, json, sys
sys.path.insert(0, '.')
from concurrent.futures import ProcessPoolExecutor, as_completed
from parser import parse_match
import pandas as pd

files = sorted(glob.glob("pdfs/**/*.pdf", recursive=True),
               key=lambda f: int(re.search(r"M(\d+)", f).group(1)))
os.makedirs("out/parsed", exist_ok=True)

def work(f):
    mnum = int(re.search(r"M(\d+)", f).group(1))
    cache = f"out/parsed/M{mnum:02d}.json"
    if os.path.exists(cache):
        return mnum, "cached"
    try:
        row = parse_match(f)
        json.dump(row, open(cache, "w"))
        return mnum, "ok"
    except Exception as e:
        json.dump({"file": os.path.basename(f), "error": repr(e)},
                  open(f"out/parsed/M{mnum:02d}.ERR.json", "w"))
        return mnum, f"ERR {e}"

if __name__ == "__main__":
    with ProcessPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(work, f) for f in files]
        for fut in as_completed(futs):
            m, s = fut.result()
            print(f"M{m:02d} {s}", flush=True)
    rows = [json.load(open(p)) for p in sorted(glob.glob("out/parsed/M*.json"))
            if "ERR" not in p]
    pd.DataFrame(rows).sort_values("match_number").to_csv(
        "out/all_matches_wide.csv", index=False)
    print("DONE", len(rows))
