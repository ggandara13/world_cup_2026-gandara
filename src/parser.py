"""PMSR parser: extract team-level match data from FIFA Post Match Summary Reports."""
import pdfplumber, re, glob, os, sys, warnings, logging
import pandas as pd

logging.getLogger("pdfminer").setLevel(logging.ERROR)
warnings.filterwarnings("ignore")

NUM = r"[\d.]+"

def clean(s):
    return s.replace("\u0000", "ff").strip()

def page_texts(path):
    out = []
    with pdfplumber.open(path) as pdf:
        for p in pdf.pages:
            out.append(clean(p.extract_text() or ""))
    return out

def find_page(texts, *keywords, exclude=None):
    """Return first page text whose first 3 lines contain all keywords."""
    for t in texts:
        head = "\n".join(t.split("\n")[:4])
        if all(k.lower() in head.lower() for k in keywords):
            if exclude and any(e.lower() in head.lower() for e in exclude):
                continue
            return t
    return None

def parse_cover(t):
    lines = [l for l in t.split("\n") if l.strip()]
    m = None
    for l in lines:
        m = re.match(r"^(.+?)\s+(\d+)\s*-\s*(\d+)\s+(.+)$", l)
        if m and "Match" not in l:
            break
    home, hg, ag, away = m.group(1), int(m.group(2)), int(m.group(3)), m.group(4)
    stage_line = next(l for l in lines if re.search(r"Match \d+", l))
    sm = re.match(r"^(.*?)\s*-\s*Match (\d+)", stage_line)
    date_line = next(l for l in lines if re.search(r"\d{1,2} \w+ 2026", l))
    venue = lines[lines.index(date_line) + 2] if len(lines) > lines.index(date_line) + 2 else ""
    return {"home_team": home.strip(), "away_team": away.strip(),
            "home_goals": hg, "away_goals": ag,
            "stage": sm.group(1).strip(), "match_number": int(sm.group(2)),
            "date": date_line.strip(), "venue": venue.strip()}

KEY_METRICS = [
    ("Goals", "goals", int),
    ("xG", "xg", float),
    ("Attempts at Goal", "attempts", "paren"),
    ("Total Passes", "passes", "paren"),
    ("Pass Completion", "pass_completion_pct", "pct"),
    ("Completed Line Breaks", "completed_line_breaks", int),
    ("Defensive Line Breaks", "defensive_line_breaks", int),
    ("Receptions in the Final Third", "receptions_final_third", int),
    ("Crosses", "crosses", int),
    ("Ball Progressions", "ball_progressions", int),
    ("Defensive Pressures Applied", "pressures", "paren"),
    ("Forced Turnovers", "forced_turnovers", int),
    ("Second Balls", "second_balls", int),
    ("Total Distance Covered", "total_distance_km", "km"),
    ("Zone 4", "zone4_sprinting_km", "km"),
]

def parse_key_stats(t):
    d = {}
    poss = re.search(rf"Total ({NUM})% ({NUM})% ({NUM})% Total", t)
    if poss:
        d["home_possession_pct"] = float(poss.group(1))
        d["away_possession_pct"] = float(poss.group(3))
        d["contested_possession_pct"] = float(poss.group(2))
    for label, key, kind in KEY_METRICS:
        for line in t.split("\n"):
            if label in line and re.match(rf"^{NUM}", line):
                if kind == "paren":
                    m = re.match(rf"^(\d+) \((\d+)\).*?(\d+) \((\d+)\)$", line)
                    if m:
                        d[f"home_{key}"] = int(m.group(1)); d[f"home_{key}_sub"] = int(m.group(2))
                        d[f"away_{key}"] = int(m.group(3)); d[f"away_{key}_sub"] = int(m.group(4))
                elif kind == "pct":
                    m = re.match(rf"^({NUM}) ?%.*?({NUM}) ?%$", line)
                    if m:
                        d[f"home_{key}"] = float(m.group(1)); d[f"away_{key}"] = float(m.group(2))
                elif kind == "km":
                    m = re.match(rf"^({NUM}) km.*?({NUM}) km$", line)
                    if m:
                        d[f"home_{key}"] = float(m.group(1)); d[f"away_{key}"] = float(m.group(2))
                else:
                    m = re.match(rf"^({NUM}) .*? ({NUM})$", line)
                    if m:
                        d[f"home_{key}"] = kind(float(m.group(1)))
                        d[f"away_{key}"] = kind(float(m.group(2)))
                break
    return d

PHASES = ["Build Up Unopposed", "Build Up Opposed", "Progression", "Final Third",
          "Long Ball", "Attacking Transition", "Counter Attack", "Set Piece",
          "High Press", "Mid Press", "Low Press", "High Block", "Mid Block",
          "Low Block", "Recovery", "Defensive Transition", "Counter-press"]

def parse_phases(t):
    d = {}
    for ph in PHASES:
        m = re.search(rf"^({NUM})% {re.escape(ph)} ({NUM})%$", t, re.M)
        if m:
            key = "phase_" + ph.lower().replace(" ", "_").replace("-", "_")
            d[f"home_{key}"] = float(m.group(1)); d[f"away_{key}"] = float(m.group(2))
    return d

PRESSURE_ROWS = [
    ("Total Pressures", "total_pressures", ""),
    ("Direct Pressures", "direct_pressures", ""),
    ("Avg Pressure Duration", "avg_pressure_duration_s", "s"),
    ("Ball Recovery Time", "ball_recovery_time_s", "s"),
    ("Pushing on into Pressing", "pushing_on_into_pressing", ""),
    ("Pushing on", "pushing_on", ""),
    ("Pressing Direction Inside", "pressing_inside", ""),
    ("Pressing Direction Outside", "pressing_outside", ""),
]

def parse_pressure(t):
    d = {}
    for label, key, suf in PRESSURE_ROWS:
        m = re.search(rf"^({NUM}){suf} {re.escape(label)} ({NUM}){suf}$", t, re.M)
        if m:
            d[f"home_{key}"] = float(m.group(1)); d[f"away_{key}"] = float(m.group(2))
    return d

def parse_line_breaks_team(t):
    """Team line-breaks summary page: total + through/around/over att-comp."""
    d = {}
    m = re.search(r"Attempted Line Breaks\n(?:.*?)(\d+)\n(\d+) (\d+) (\d+) (\d+) (\d+) (\d+)\n", t)
    if not m:
        m = re.search(r"(\d+)\n(\d+) (\d+) (\d+) (\d+) (\d+) (\d+)\nAttempted Complete", t)
    if m:
        d["lb_attempted_total"] = int(m.group(1))
        d["lb_through_att"], d["lb_through_comp"] = int(m.group(2)), int(m.group(3))
        d["lb_around_att"], d["lb_around_comp"] = int(m.group(4)), int(m.group(5))
        d["lb_over_att"], d["lb_over_comp"] = int(m.group(6)), int(m.group(7))
    return d

def parse_def_actions(t):
    d = {}
    m = re.search(r"^(\d+) (\d+) (\d+) (\d+) ([\d.]+) Regains$", t, re.M) or \
        re.search(r"^(\d+) (\d+) (\d+) (\d+) ([\d.]+)", t, re.M)
    if m:
        d["def_forced_turnovers"] = int(m.group(1))
        d["def_possession_regained"] = int(m.group(2))
        d["def_interceptions"] = int(m.group(3))
        d["def_tackles"] = int(m.group(4))
        d["def_actions_ratio"] = float(m.group(5))
    return d

def parse_goal_prevention(t):
    d = {}
    nums = re.findall(r"^(\d+) (\d+) (\d+) (\d+) (\d+) (\d+) (\d+)$", t, re.M)
    if nums:
        v = list(map(int, nums[-1]))
        d["gk_attempts_faced"] = v[0]; d["gk_interventions"] = v[1]
        d["gk_save_retain"] = v[2]; d["gk_deflect_retain"] = v[3]
        d["gk_save_deflect"] = v[4]; d["gk_save_attempt"] = v[5]
        d["gk_no_save_attempt"] = v[6]
    m = re.search(r"^(\d+) (\d+)\nTotal Attempts on Goal", t, re.M)
    if m:
        d["gk_save_pct"] = int(m.group(2))
    return d

def parse_set_plays(t):
    d = {}
    m = re.search(r"^(\d+) Delivery Type", t, re.M)
    if m: d["sp_total"] = int(m.group(1))
    m = re.search(r"^(\d+) (\d+)\nTotal Free Kicks Total Penalties", t, re.M)
    if m: d["sp_free_kicks"] = int(m.group(1)); d["sp_penalties"] = int(m.group(2))
    m = re.search(r"^(\d+) (\d+)\nTotal Corners Total Throw Ins", t, re.M)
    if m: d["sp_corners"] = int(m.group(1)); d["sp_throw_ins"] = int(m.group(2))
    return d

def parse_match(path):
    texts = page_texts(path)
    cover = parse_cover(texts[0])
    home, away = cover["home_team"], cover["away_team"]
    row = dict(cover)
    row["file"] = os.path.basename(path)

    t = find_page(texts, "Key Statistics")
    if t: row.update(parse_key_stats(t))
    t = find_page(texts, "Phases of Play")
    if t: row.update(parse_phases(t))
    t = find_page(texts, "Defensive Pressure")
    if t: row.update(parse_pressure(t))

    # per-team pages: title contains team name
    for side, team in [("home", home), ("away", away)]:
        t = find_page(texts, "Line Breaks", team, exclude=["Passing"])
        if t and "Attempted Line Breaks" in t and "Player" not in t.split("\n")[3]:
            for k, v in parse_line_breaks_team(t).items():
                row[f"{side}_{k}"] = v
        t = find_page(texts, "Defensive Actions", team)
        if t:
            for k, v in parse_def_actions(t).items():
                row[f"{side}_{k}"] = v
        t = find_page(texts, "Goal Prevention", team)
        if t:
            for k, v in parse_goal_prevention(t).items():
                row[f"{side}_{k}"] = v
        t = find_page(texts, "Set Plays", team)
        if t:
            for k, v in parse_set_plays(t).items():
                row[f"{side}_{k}"] = v

    # extra time detection from GK involvement timeline axis
    t = find_page(texts, "Goalkeeping Involvement")
    row["went_to_extra_time"] = 1 if (t and re.search(r"\b115 120\b", t)) else 0
    return row

if __name__ == "__main__":
    files = sorted(glob.glob("pdfs/**/*.pdf", recursive=True),
                   key=lambda f: int(re.search(r"M(\d+)", f).group(1)))
    rows, errors = [], []
    for f in files:
        try:
            rows.append(parse_match(f))
            print(f"OK  {os.path.basename(f)}", flush=True)
        except Exception as e:
            errors.append((f, repr(e)))
            print(f"ERR {os.path.basename(f)}: {e}", flush=True)
    df = pd.DataFrame(rows).sort_values("match_number")
    df.to_csv("out/all_matches_wide.csv", index=False)
    print(f"\nparsed {len(df)} matches, {len(errors)} errors")
    if errors:
        for f, e in errors: print("  ", f, e)
    # missingness report
    miss = df.isna().sum()
    miss = miss[miss > 0]
    print("\ncolumns with missing values:" if len(miss) else "\nno missing values")
    print(miss.to_string() if len(miss) else "")
