"""
analyze_results.py - compute the Section 5 results from the trials logged by run_trial.py.

Run from the project folder after the experiments:
    python -m pip install matplotlib numpy
    python scripts/analyze_results.py                         # reads results/trials.jsonl
    python scripts/analyze_results.py --log my_trials.jsonl --out results --formats png,pdf

Any attempt type is accepted. Types with a special meaning:
    genuine   - the enrolled user verifies as themselves          -> FRR, FTA
    impostor  - a different person, live, claims a user's identity -> FAR, DET curve
Every other type (no_face, non_frontal, photo_print, photo_screen,
or any name you choose) is reported as a capture-condition / attack test: share of attempts
accepted, reasons for rejection and distances.

Outputs (in the --out folder):
    summary.md             all tables for Section 5, ready to copy into the paper
    summary.json           the same numbers in machine-readable form
    acceptance_by_type.*   share of attempts accepted for each attempt type (always drawn)
    distance_by_type.*     dot plot: one dot per attempt (median distance), one row per type
                           (drawn when at least one type has distances)
    det_curve.*            detection error trade-off curve (only when genuine AND impostor
                           attempts with >= 3 samples exist)
Charts are greyscale by default (print-safe); add --color for colour versions.

Decision rule (Eq. 6): accepted <=> n >= 3, median(d) <= tau and share(d <= tau) >= 0.8.
Attempts cancelled with Esc or made against a user without a template are excluded and counted.
"""
import argparse
import json
import math
import os
import statistics
import time
from collections import defaultdict

import numpy as np

TAU = 0.6
MIN_SAMPLES = 3
MIN_FRACTION = 0.8
FORMATS = ["png"]
GRAYSCALE = True           # default: print-safe greyscale; use --color for colour charts
GREY_FILL, GREY_LINE = "#7a7a7a", "#000000"

# fixed colour per attempt type (colour follows the type, never its position in the chart)
TYPE_ORDER = ["genuine", "impostor", "photo_print", "photo_screen", "no_face", "non_frontal"]
SLOTS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]
INK, MUTED, GRID = "#1f1f1e", "#6b6a64", "#e4e3de"
LABELS = {"genuine": "Genuine", "impostor": "Impostor (other person)", "photo_print": "Printed photo",
          "photo_screen": "Photo on screen", "no_face": "No face", "non_frontal": "Non-frontal face"}


def label(t):
    return LABELS.get(t, str(t).replace("_", " ").capitalize())


def ordered_types(types):
    known = [t for t in TYPE_ORDER if t in types]
    return known + sorted(str(t) for t in types if t not in TYPE_ORDER)


def colour(t, all_types):
    """Known types keep a fixed colour; other types take the first colour not used by a type present; grey after that.
    In greyscale mode every type uses the same grey: each bar row and histogram panel is labelled with its type,
    so identity never depends on colour."""
    if GRAYSCALE:
        return GREY_FILL
    if t in TYPE_ORDER:
        return SLOTS[TYPE_ORDER.index(t)]
    used = {SLOTS[TYPE_ORDER.index(x)] for x in all_types if x in TYPE_ORDER}
    free = [c for c in SLOTS if c not in used]
    others = sorted(str(x) for x in all_types if x not in TYPE_ORDER)
    i = others.index(str(t))
    return free[i] if i < len(free) else "#8a8984"


# --------------------------------------------------------------------------- core
def accepted(distances, tau=TAU):
    n = len(distances)
    if n < MIN_SAMPLES:
        return False
    within = sum(1 for d in distances if d <= tau) / n
    return statistics.median(distances) <= tau and within >= MIN_FRACTION


def wilson(k, n, z=1.96):
    """95% Wilson score interval for k successes in n trials, as fractions."""
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (max(0.0, centre - half), min(1.0, centre + half))


def rate(k, n):
    lo, hi = wilson(k, n)
    return {"k": k, "n": n, "rate": (k / n if n else float("nan")), "ci_low": lo, "ci_high": hi}


def pct(r):
    if r["n"] == 0:
        return "n/a"
    return "{:.2f}% [{:.2f}, {:.2f}] ({}/{})".format(100 * r["rate"], 100 * r["ci_low"], 100 * r["ci_high"], r["k"], r["n"])


def load(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]



def distances_of(rec):
    return (rec["result"].get("verification") or {}).get("distances") or []


def is_accepted(rec):
    """Accepted under the current rule and threshold (re-evaluated from the logged distances)."""
    return accepted(distances_of(rec))


def usable(rec):
    return rec["result"].get("reason") not in ("cancelled", "user not enrolled")


def mean_sd(xs):
    xs = [x for x in xs if x is not None]
    if not xs:
        return None
    return {"n": len(xs), "mean": statistics.mean(xs), "sd": statistics.stdev(xs) if len(xs) > 1 else 0.0,
            "median": statistics.median(xs), "min": min(xs), "max": max(xs)}


def fmt_ms(s, digits=2):
    if not s:
        return "n/a"
    return "{:.{d}f} ± {:.{d}f} (median {:.{d}f}, n = {})".format(s["mean"], s["sd"], s["median"], s["n"], d=digits)


def outcome(rec):
    if is_accepted(rec):
        return "accepted"
    reason = rec["result"].get("reason")
    if reason:
        return reason
    return "rejected: fewer than {} samples".format(MIN_SAMPLES) if len(distances_of(rec)) < MIN_SAMPLES \
        else "rejected: no match"


# --------------------------------------------------------------------------- analysis
def analyse(trials):
    out = {"excluded": defaultdict(int)}
    for t in trials:
        if not usable(t):
            out["excluded"][t["result"].get("reason")] += 1
    out["excluded"] = dict(out["excluded"])
    trials = [t for t in trials if usable(t)]
    types = ordered_types({t.get("type", "unknown") for t in trials})
    out["types"] = types
    by_type = {ty: [t for t in trials if str(t.get("type", "unknown")) == ty] for ty in types}
    gen, imp = by_type.get("genuine", []), by_type.get("impostor", [])

    # operating point
    out["overall"] = {
        "FRR": rate(sum(1 for t in gen if not is_accepted(t)), len(gen)),
        "FAR": rate(sum(1 for t in imp if is_accepted(t)), len(imp)),
        "FTA": rate(sum(1 for t in gen if len(distances_of(t)) < MIN_SAMPLES), len(gen)),
        "genuine_participants": len({t["participant"] for t in gen}),
        "impostor_pairs": len({(t["participant"], t["claimed"]) for t in imp}),
    }
    gen_acq = [t for t in gen if len(distances_of(t)) >= MIN_SAMPLES]
    imp_acq = [t for t in imp if len(distances_of(t)) >= MIN_SAMPLES]
    out["acquired_at_tau"] = {"FRR": rate(sum(1 for t in gen_acq if not is_accepted(t)), len(gen_acq)),
                              "FAR": rate(sum(1 for t in imp_acq if is_accepted(t)), len(imp_acq))}

    # every attempt type: share accepted, outcomes, distances
    out["by_type"] = {}
    for ty in types:
        recs = by_type[ty]
        outcomes = defaultdict(int)
        for t in recs:
            outcomes[outcome(t)] += 1
        measured = [t for t in recs if distances_of(t)]          # attempts with at least one face sample
        meds = [statistics.median(distances_of(t)) for t in measured]
        out["by_type"][ty] = {"accepted": rate(sum(1 for t in recs if is_accepted(t)), len(recs)),
                              "accepted_measured": rate(sum(1 for t in measured if is_accepted(t)), len(measured)),
                              "outcomes": dict(outcomes), "medians": meds, "median_stats": mean_sd(meds)}

    # per light level and per machine (genuine / impostor)
    for key in ("lux", "machine"):
        groups = defaultdict(lambda: {"g": [], "i": []})
        for t in gen:
            groups[str(t.get(key))]["g"].append(t)
        for t in imp:
            groups[str(t.get(key))]["i"].append(t)
        out["by_" + key] = {}
        for k in sorted(groups, key=lambda x: (len(x), x)):
            g, i = groups[k]["g"], groups[k]["i"]
            out["by_" + key][k] = {
                "FRR": rate(sum(1 for t in g if not is_accepted(t)), len(g)),
                "FAR": rate(sum(1 for t in i if is_accepted(t)), len(i)),
                "FTA": rate(sum(1 for t in g if len(distances_of(t)) < MIN_SAMPLES), len(g)),
                "genuine_median_distance": mean_sd([statistics.median(distances_of(t)) for t in g if distances_of(t)]),
            }

    # threshold sweep for the DET curve (acquired genuine and impostor attempts)
    taus = np.round(np.arange(0.0, 1.5001, 0.001), 3)
    if gen_acq and imp_acq:
        far = [sum(accepted(distances_of(t), x) for t in imp_acq) / len(imp_acq) for x in taus]
        frr = [sum(not accepted(distances_of(t), x) for t in gen_acq) / len(gen_acq) for x in taus]
        out["sweep"] = {"tau": taus.tolist(), "far": far, "frr": frr}
    out["n_gen_acq"], out["n_imp_acq"] = len(gen_acq), len(imp_acq)

    # performance (genuine attempts, per machine)
    out["performance"] = {}
    for m in sorted({str(t.get("machine")) for t in gen}):
        g = [t for t in gen if str(t.get("machine")) == m]
        out["performance"][m] = {
            "verification_s": mean_sd([(t["result"].get("liveness") or {}).get("elapsed_s") for t in g]),
            "end_to_end_s": mean_sd([t.get("wall_s") for t in g]),
            "fps": mean_sd([(t["result"].get("liveness") or {}).get("fps") for t in g]),
            "fewer_than_5_samples": rate(sum(1 for t in g if len(distances_of(t)) < 5), len(g)),
        }
    return out


# --------------------------------------------------------------------------- figures
def save(fig, path):
    """Save the figure in every requested format (PNG/TIFF at 600 dpi; PDF/SVG/EPS as vector graphics)."""
    base = os.path.splitext(path)[0]
    saved = []
    for fmt in FORMATS:
        kw = {"dpi": 600} if fmt in ("png", "tif", "tiff") else {}
        if fmt in ("tif", "tiff"):
            kw["pil_kwargs"] = {"compression": "tiff_lzw"}
        target = base + "." + fmt
        try:
            fig.savefig(target, facecolor="white", **kw)
        except PermissionError:
            target = "{}_{}.{}".format(base, time.strftime("%Y%m%d_%H%M%S"), fmt)
            fig.savefig(target, facecolor="white", **kw)
            print("NOTE: the previous file is open or locked; saved as", target)
        saved.append(os.path.abspath(target))
    return saved


def style(ax):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(MUTED)
        ax.spines[side].set_linewidth(0.8)
    ax.tick_params(colors=MUTED, labelcolor=INK, labelsize=8, width=0.8)
    ax.grid(True, color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)


def plt_module():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    return plt


def acceptance_plot(res, path):
    """Horizontal bars: share of attempts accepted for each attempt type, with k/n labels."""
    plt = plt_module()
    # Types with a measured face use the same attempts as the distance chart. Types in which no attempt
    # measured a face (e.g. no_face) have no distances at all; they are shown from all their attempts.
    types = [t for t in res["types"] if res["by_type"][t]["accepted"]["n"]]
    fig, ax = plt.subplots(figsize=(5.6, 0.45 * len(types) + 1.0), dpi=300)
    style(ax)
    ax.grid(axis="y", visible=False)
    ys = np.arange(len(types))[::-1]
    for y, t in zip(ys, types):
        measured = res["by_type"][t]["accepted_measured"]
        r = measured if measured["n"] else res["by_type"][t]["accepted"]
        note = "" if measured["n"] else ", no face detected"
        ax.barh(y, 100 * r["rate"], height=0.55, color=colour(t, res["types"]))
        ax.text(100 * r["rate"] + 1.5, y, "{:.0f}%  ({}/{}{})".format(100 * r["rate"], r["k"], r["n"], note),
                va="center", fontsize=8, color=INK)
    ax.set_yticks(ys, [label(t) for t in types])
    ax.set_xlim(0, 125)
    ax.set_xticks([0, 25, 50, 75, 100])
    ax.set_xlabel("Attempts accepted (%)", fontsize=9, color=INK)
    fig.tight_layout()
    files = save(fig, path)
    plt.close(fig)
    return files


def _swarm_offsets(values, width=0.02, step=0.14, max_off=0.42):
    """Vertical offsets so that dots with similar distances sit side by side instead of on top of each other."""
    cands = [0.0] + [sgn * m * step for m in range(1, int(round(max_off / step)) + 1) for sgn in (1, -1)]
    offsets = np.zeros(len(values))
    placed = []                                   # (x, offset) of dots already placed in this row
    for k in np.argsort(values):
        x = values[k]
        chosen = next((off for off in cands
                       if all(abs(x - px) >= width or abs(off - po) >= step * 0.9 for px, po in placed)), None)
        if chosen is None:                        # more than 7 identical values: allow overlap
            chosen = cands[len(placed) % len(cands)]
        offsets[k] = chosen
        placed.append((x, chosen))
    return offsets


def distance_plot(res, path):
    """Dot plot: one dot per attempt (its median distance), one row per attempt type. Nothing is merged or binned."""
    plt = plt_module()
    types = [t for t in res["types"] if res["by_type"][t]["medians"]]
    fig, ax = plt.subplots(figsize=(5.8, 0.62 * len(types) + 2.0), dpi=300)
    style(ax)
    ax.grid(axis="y", visible=False)
    ys = np.arange(len(types))[::-1]
    # reading guide: hatched = treated as a different person (distance above tau)
    ax.axvspan(TAU, 1.2, facecolor="none", edgecolor="#c4c4c4", hatch="///", linewidth=0, zorder=0)
    for y, t in zip(ys, types):
        meds = np.array(res["by_type"][t]["medians"], float)
        off = _swarm_offsets(meds)
        fill = "#4d4d4d" if GRAYSCALE else colour(t, res["types"])
        ax.scatter(meds, y + off, s=34, color=fill, edgecolor="white", linewidth=0.8, zorder=3)
        m = float(np.mean(meds))                       # mean of the dots in this row
        ax.plot([m, m], [y - 0.46, y + 0.46], color=INK, linewidth=1.6, zorder=4, solid_capstyle="butt")
        ax.text(1.19, y, "mean = {:.3f}".format(m), fontsize=8, color=INK, va="center", ha="right", zorder=5,
                bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="none"))
    ax.axvline(TAU, color=INK, linewidth=1, linestyle=(0, (4, 3)), zorder=2)
    ax.text(TAU + 0.012, ys[0] + 0.48, "\u03c4 = {:.1f}".format(TAU), fontsize=8, color=INK, va="center", zorder=5,
            bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none"))
    ax.set_yticks(ys, ["{}  (n = {})".format(label(t), len(res["by_type"][t]["medians"])) for t in types])
    ax.set_ylim(-0.6, len(types) - 0.4)
    ax.set_xlim(0, 1.2)
    ax.set_xlabel("Euclidean distance between the live 128-D face descriptor\nand the user's enrolled template\n"
                  "(dot = median of one attempt, bar = mean per type)", fontsize=9, color=INK)
    from matplotlib.patches import Patch
    from matplotlib.lines import Line2D
    handles = [Line2D([0], [0], color=INK, linewidth=1, linestyle=(0, (4, 3)),
                      label="\u03c4 = {:.1f}: decision threshold recommended for the dlib model".format(TAU)),
               Patch(facecolor="white", edgecolor="#9a9a9a", hatch="///",
                     label="Above {:.1f}: treated as a different person".format(TAU))]
    fig.legend(handles=handles, loc="lower center", ncol=1, frameon=False, fontsize=8,
               handlelength=2.2, bbox_to_anchor=(0.5, 0.0))
    fig.tight_layout(rect=(0, 0.11 if len(types) > 2 else 0.16, 1, 1))
    files = save(fig, path)
    plt.close(fig)
    return files


def det_plot(res, path):
    plt = plt_module()
    nd = statistics.NormalDist()
    far, frr, tau = (np.array(res["sweep"][k], float) for k in ("far", "frr", "tau"))
    lo_x, lo_y = 0.5 / max(res["n_imp_acq"], 1), 0.5 / max(res["n_gen_acq"], 1)
    probit = lambda p, lo: nd.inv_cdf(min(max(p, lo), 1 - lo))
    x = [probit(p, lo_x) for p in far]
    y = [probit(p, lo_y) for p in frr]
    fig, ax = plt.subplots(figsize=(4.8, 4.2), dpi=300)
    style(ax)
    line = GREY_LINE if GRAYSCALE else SLOTS[0]
    ax.plot(x, y, color=line, linewidth=2, solid_capstyle="round")
    i = int(np.argmin(np.abs(tau - TAU)))
    ax.plot(x[i], y[i], "o", color=line, markersize=7, markeredgecolor="white", markeredgewidth=1.5, zorder=3)
    ax.annotate("τ = {:.1f}".format(TAU), (x[i], y[i]), xytext=(-46, -16), textcoords="offset points", fontsize=8,
                color=INK, bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none"))
    ticks, labels = [0.001, 0.01, 0.05, 0.2, 0.5, 0.8], ["0.1", "1", "5", "20", "50", "80"]
    ax.set_xticks([nd.inv_cdf(t) for t in ticks], labels)
    ax.set_yticks([nd.inv_cdf(t) for t in ticks], labels)
    lim = (nd.inv_cdf(min(lo_x, lo_y, 0.001)) - 0.1, nd.inv_cdf(0.9))
    ax.set_xlim(*lim)
    ax.set_ylim(*lim)
    ax.set_xlabel("False acceptance rate, FAR (%)", fontsize=9, color=INK)
    ax.set_ylabel("False rejection rate, FRR (%)", fontsize=9, color=INK)
    ax.set_title("Acquired attempts (≥ {} samples)".format(MIN_SAMPLES), fontsize=8, color=MUTED, loc="left")
    fig.tight_layout()
    files = save(fig, path)
    plt.close(fig)
    return files


# --------------------------------------------------------------------------- report
def report(res):
    L = ["# Section 5 results (generated by analyze_results.py)", ""]
    o, a = res["overall"], res["acquired_at_tau"]
    L += ["## Verification accuracy at τ = {}".format(TAU), "",
          "| Metric | Value [95% CI] (count) |", "|---|---|",
          "| FRR (genuine attempts rejected) | {} |".format(pct(o["FRR"])),
          "| FAR (impostor attempts accepted) | {} |".format(pct(o["FAR"])),
          "| FTA (genuine, < {} samples) | {} |".format(MIN_SAMPLES, pct(o["FTA"])),
          "| FRR, acquired attempts only | {} |".format(pct(a["FRR"])),
          "| FAR, acquired attempts only | {} |".format(pct(a["FAR"])),
          "| Genuine participants / impostor pairs | {} / {} |".format(o["genuine_participants"], o["impostor_pairs"]), ""]
    if not o["FAR"]["n"]:
        L += ["No impostor attempts logged: FAR and the DET curve need live attempts by other people (type 'impostor').", ""]
    if res["excluded"]:
        L += ["Excluded attempts: " + ", ".join("{} {}".format(v, k) for k, v in res["excluded"].items()), ""]


    L += ["## All attempt types", "",
          "| Type | Accepted, all attempts [95% CI] (count) | Accepted, attempts with a distance (charts) | "
          "Median distance per attempt (mean ± SD) | Outcomes |",
          "|---|---|---|---|---|"]
    for t in res["types"]:
        b = res["by_type"][t]
        L.append("| {} | {} | {} | {} | {} |".format(label(t), pct(b["accepted"]), pct(b["accepted_measured"]),
                                               fmt_ms(b["median_stats"], 3),
                                               ", ".join("{}: {}".format(k, v) for k, v in b["outcomes"].items())))
    L += ["", "Both charts use only attempts in which at least one face sample was measured, so their totals match. "
          "Types in which no attempt measured a face (e.g. no face) have no distances; the acceptance chart shows "
          "them from all their attempts and they do not appear in the distance chart.", "",
          "## By light level (lux)", "", "| Lux | FRR | FAR | FTA | Genuine median distance |", "|---|---|---|---|---|"]
    for k, v in res["by_lux"].items():
        L.append("| {} | {} | {} | {} | {} |".format(k, pct(v["FRR"]), pct(v["FAR"]), pct(v["FTA"]),
                                                    fmt_ms(v["genuine_median_distance"], 3)))
    L += ["", "## By computer", "", "| Machine | FRR | FAR | FTA |", "|---|---|---|---|"]
    for k, v in res["by_machine"].items():
        L.append("| {} | {} | {} | {} |".format(k, pct(v["FRR"]), pct(v["FAR"]), pct(v["FTA"])))
    L += ["", "## Performance (genuine attempts)", "",
          "| Machine | Verification time (s) | End-to-end time (s) | Frames per second | Fewer than 5 samples |",
          "|---|---|---|---|---|"]
    for k, v in res["performance"].items():
        L.append("| {} | {} | {} | {} | {} |".format(k, fmt_ms(v["verification_s"]), fmt_ms(v["end_to_end_s"]),
                                                    fmt_ms(v["fps"]), pct(v["fewer_than_5_samples"])))
    return "\n".join(L) + "\n"


def main():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", default=os.path.join(here, "results", "trials.jsonl"))
    ap.add_argument("--out", default=os.path.join(here, "results"))
    ap.add_argument("--formats", default="png", help="figure formats, e.g. png,pdf,svg,tif,eps")
    ap.add_argument("--color", action="store_true", help="colour charts instead of the default greyscale")
    args = ap.parse_args()
    global FORMATS, GRAYSCALE
    GRAYSCALE = not args.color
    FORMATS = [f.strip().lower() for f in args.formats.split(",") if f.strip()]

    trials = load(args.log)
    counts = defaultdict(int)
    for t in trials:
        counts[t.get("type", "unknown")] += 1
    print("Attempts per type:", dict(counts))
    res = analyse(trials)
    os.makedirs(args.out, exist_ok=True)
    text = report(res)
    with open(os.path.join(args.out, "summary.md"), "w", encoding="utf-8") as f:
        f.write(text)
    slim = {k: v for k, v in res.items() if k != "sweep"}
    with open(os.path.join(args.out, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(slim, f, indent=2)
    print(text)

    saved = acceptance_plot(res, os.path.join(args.out, "acceptance_by_type.png"))
    if any(res["by_type"][t]["medians"] for t in res["types"]):
        saved += distance_plot(res, os.path.join(args.out, "distance_by_type.png"))
    if "sweep" in res:
        saved += det_plot(res, os.path.join(args.out, "det_curve.png"))
    else:
        print("DET curve skipped (not an error): it needs genuine AND impostor attempts with at least {} samples "
              "(found {} genuine, {} impostor).".format(MIN_SAMPLES, res["n_gen_acq"], res["n_imp_acq"]))
    for f in saved:
        print("Figure saved:", f)
    print("Results written to", os.path.abspath(args.out))


if __name__ == "__main__":
    main()
