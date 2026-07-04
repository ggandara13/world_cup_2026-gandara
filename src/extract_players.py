"""Extract player-level tables (Physical Data, In Possession - Distributions)
from PMSR PDFs. Player table numerals use a private-use-area cipher font:
U+E071..U+E07A -> digits 0-9, U+E094 -> decimal point.
Only the tail pages are scanned (tables live at the end of every report).
"""
import pdfplumber, re, glob, os, json, sys, logging, warnings
import pandas as pd

logging.getLogger("pdfminer").setLevel(logging.ERROR)
warnings.filterwarnings("ignore")

CIPHER = {chr(0xE071 + d): str(d) for d in range(10)}
CIPHER[chr(0xE094)] = "."
TABLE = str.maketrans(CIPHER)

def decode(s):
    return s.translate(TABLE).replace("\u0000", "ff")

ROW = re.compile(r"^(\d{1,2}) ([A-Za-zÀ-ÿ'’\-\. ]+?) ((?:[\d.]+%? ?)+)$")

def parse_rows(text, n_expected):
    """Parse 'shirt Name NUM NUM ...' rows; returns list of (shirt, name, [nums])."""
    out = []
    for line in text.split("\n"):
        m = ROW.match(line.strip())
        if not m:
            continue
        nums = m.group(3).replace("%", "").split()
        if len(nums) < 3:
            continue
        out.append((int(m.group(1)), m.group(2).strip(),
                    [float(x) for x in nums]))
    return out

PHY_COLS = ["total_distance_m", "zone1_m", "zone2_m", "zone3_m", "zone4_m",
            "zone5_m", "high_speed_runs", "sprints", "top_speed_kmh"]
DIST_COLS = ["passes_att", "passes_comp", "pass_pct", "switches",
             "crosses_att", "crosses_comp", "lb_att", "lb_comp", "lb_pct",
             "ball_prog", "take_ons", "step_ins", "attempts", "goals"]

def extract_match(path):
    mnum = int(re.search(r"M(\d+)", path).group(1))
    recs = []
    with pdfplumber.open(path) as pdf:
        n = len(pdf.pages)
        # scan tail pages only: physical + distributions all live in last ~15
        for i in range(max(0, n - 15), n):
            t = decode(pdf.pages[i].extract_text() or "")
            head = " ".join(t.split("\n")[:3])
            kind = None
            if "Physical Data" in head:
                kind, cols = "physical", PHY_COLS
            elif "In Possession - Distributions" in head:
                kind, cols = "distributions", DIST_COLS
            else:
                continue
            # team name: exact title line "Physical Data X" / "In Possession - Distributions X"
            team = ""
            for line in t.split("\n")[:4]:
                tm = re.match(
                    r"^(?:Physical Data|In Possession - Distributions)\s+(.+?)\s*$",
                    line.strip())
                if tm:
                    team = tm.group(1).strip()
                    break
            for shirt, name, nums in parse_rows(t, len(cols)):
                rec = {"match_number": mnum, "team": team, "kind": kind,
                       "shirt": shirt, "player": name}
                vals = nums[:len(cols)] if len(nums) >= len(cols) else \
                    nums + [None] * (len(cols) - len(nums))
                rec.update(dict(zip(cols, vals)))
                rec["n_nums"] = len(nums)
                recs.append(rec)
    return recs

if __name__ == "__main__":
    files = sorted(glob.glob("pdfs/**/*.pdf", recursive=True),
                   key=lambda f: int(re.search(r"M(\d+)", f).group(1)))
    os.makedirs("out/players", exist_ok=True)
    for f in files:
        mnum = int(re.search(r"M(\d+)", f).group(1))
        cache = f"out/players/M{mnum:02d}.json"
        if os.path.exists(cache):
            continue
        try:
            json.dump(extract_match(f), open(cache, "w"))
            print(f"M{mnum:02d} ok", flush=True)
        except Exception as e:
            print(f"M{mnum:02d} ERR {e}", flush=True)
    rows = []
    for p in sorted(glob.glob("out/players/M*.json")):
        rows += json.load(open(p))
    df = pd.DataFrame(rows)
    df[df.kind == "physical"].drop(columns=[c for c in DIST_COLS if c in df],
                                   errors="ignore").to_csv(
        "out/player_physical_all.csv", index=False)
    df[df.kind == "distributions"].drop(columns=[c for c in PHY_COLS if c in df],
                                        errors="ignore").to_csv(
        "out/player_distributions_all.csv", index=False)
    print("players extracted:", df.match_number.nunique(), "matches,",
          len(df), "rows")
