"""
analyze.py  -  statistics, slot plan and graphs from the characterization results.

How to run:
    python analyze.py                          the newest results in the folder "data"
    python analyze.py --run 20261215_101500    the results of one specific run

What it makes (in the folder data/report_<run>/):
    path_statistics.csv      every path: packets, lost, mean, median, p99, p99.9, max
    slot_plan.csv            every slot in both approaches: typical delay, jitter, slot length
    tdma_summary.csv         (after the tdma experiment) packets in slot / late / lost
    1_latency_by_path.png    the delay of every path, approach 1 next to approach 2
    2_exceedance.png         how often the delay is bigger than X -> how long a slot must be
    3_frame_plan.png         the TDMA frame of both approaches, drawn to scale
    4_latency_over_time.png  is the delay stable during the whole run?
    5_tdma_arrivals.png      (after the tdma experiment) where every packet arrived in the frame
    6_packet_size.png        (after the sizes experiment) delay as a function of the packet size
    7_guard_sweep.png        (after the guard experiment) late packets and throughput per guard interval
    8_baud_rate.png          (after paths runs at 2 or more baud rates) delay at every baud rate
    sizes_summary.csv, guard_summary.csv, baud_summary.csv   the numbers behind graphs 6-8
    9_timing_diagram.png     (after the tdma experiment) a few frames in a row: who sent when,
                             and when every packet arrived
    10_startup.png           (after the startup experiment) clock errors and packets out of
                             slot, frame by frame, for every mode
    11_startup_timing.png    (after the startup experiment) timing diagram of the first and
                             the last frames, with clock correction
    startup_summary.csv      the numbers behind graph 10
and also data/slot_plan.json: the slot lengths that the tdma experiment uses next time.

Path types:
    down   M -> S          the master to a slave (1 hop)
    up     S -> M          a slave to the master (1 hop)
    relay  S1 -> M -> S2   a slave to another slave through the master (2 hops, approach 2)
    echo   S1 -> M -> S1   a slave hears its own packet back (approach 2, not needed for TDMA)
    direct S1 -> S2        a slave heard another slave directly (should never happen)
"""
import argparse
import csv
import glob
import json
import math
import os
import statistics

import matplotlib
matplotlib.use("Agg")          # only save picture files, do not open windows
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

import config

# ---------- colors ----------
TEXT = "#191919"
TEXT_LIGHT = "#666666"
GRID = "#e5e5e5"
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"]   # one color per slot / type
LATE_COLOR = "#ec4647"

TYPE_ORDER = ["down", "up", "relay", "direct"]
TYPE_TEXT = {"down": "M -> S (down, 1 hop)",
             "up": "S -> M (up, 1 hop)",
             "relay": "S -> M -> S (relay, 2 hops)",
             "direct": "S -> S (direct, unexpected)"}
TYPE_COLOR = {"down": SERIES[0], "up": SERIES[1], "relay": SERIES[2], "direct": "#999999"}


# =====================================================================
#   Reading the files
# =====================================================================

def get_data_folder():
    code_folder = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(code_folder, config.DATA_FOLDER)


def find_file(experiment, run_id):
    """data/<experiment>_<run_id>.csv, or the newest data/<experiment>_*.csv."""
    folder = get_data_folder()
    if run_id is not None:
        path = os.path.join(folder, f"{experiment}_{run_id}.csv")
        if os.path.exists(path):
            return path
        return None
    files = glob.glob(os.path.join(folder, f"{experiment}_*.csv"))
    if len(files) == 0:
        return None
    files.sort()
    return files[-1]


def read_csv(path):
    file = open(path, newline="")
    rows = list(csv.DictReader(file))
    file.close()
    return rows


def number(value):
    """Text from the CSV -> a number (or None if empty)."""
    if value is None or value == "":
        return None
    return float(value)


def path_type(path):
    parts = path.split("->")
    if len(parts) == 3:
        if parts[0] == parts[2]:
            return "echo"
        return "relay"
    if len(parts) == 2:
        if parts[0] == "M":
            return "down"
        if parts[1] == "M":
            return "up"
        return "direct"
    return "?"


def approaches_in(rows):
    """The approaches that appear in the rows, for example ["2"] or ["1", "2"]."""
    found = []
    for row in rows:
        approach = row.get("approach", "")
        if approach in ["1", "2"] and approach not in found:
            found.append(approach)
    found.sort()
    return found


def node_order(name):
    """M first, then S1, S2, ..."""
    if name == "M":
        return 0
    return int(name[1:])


# =====================================================================
#   Statistics
# =====================================================================

def percentile(sorted_values, percent):
    """The value below which `percent` % of the values are (values must be sorted)."""
    position = percent / 100 * (len(sorted_values) - 1)
    low = math.floor(position)
    high = math.ceil(position)
    return sorted_values[low] + (sorted_values[high] - sorted_values[low]) * (position - low)


def delays_of(rows, approach, path):
    """The delays (ms, last byte) of the packets that arrived on this path, sorted."""
    delays = []
    for row in rows:
        if row["approach"] == str(approach) and row["path"] == path and row["status"] == "ok":
            delays.append(number(row["latency_last_ms"]))
    delays.sort()
    return delays


def path_statistics(rows):
    """One dictionary per (approach, path)."""
    keys = []
    for row in rows:
        if row["path"] == "?" or path_type(row["path"]) == "echo":
            continue
        key = (row["approach"], row["path"])
        if key not in keys:
            keys.append(key)
    keys.sort(key=lambda k: (k[0], TYPE_ORDER.index(path_type(k[1])), k[1]))

    table = []
    for approach, path in keys:
        lost = 0
        for row in rows:
            if row["approach"] == approach and row["path"] == path and row["status"] == "lost":
                lost = lost + 1
        delays = delays_of(rows, approach, path)
        line = {"approach": approach, "path": path, "type": path_type(path),
                "received": len(delays), "lost": lost}
        if len(delays) > 0:
            line["mean_ms"] = round(statistics.mean(delays), 1)
            line["std_ms"] = round(statistics.pstdev(delays), 1)
            line["min_ms"] = round(delays[0], 1)
            line["median_ms"] = round(percentile(delays, 50), 1)
            line["p99_ms"] = round(percentile(delays, 99), 1)
            line["p99.9_ms"] = round(percentile(delays, 99.9), 1)
            line["max_ms"] = round(delays[-1], 1)
            line["spread_ms"] = round(delays[-1] - delays[0], 1)
        table.append(line)
    return table


def slot_plan(rows):
    """How long every slot must be, in every approach.

    A slot ends only after its packet reached ALL the units that must hear it:
        approach 1: slot of M -> all slaves,  slot of a slave -> only M
        approach 2: slot of M -> all slaves,  slot of a slave -> M and the other slaves (relay)
    For every packet we take the delay of the LAST unit that got it.
    slot = that delay at PLAN_PERCENTILE  +  PLAN_MARGIN_MS
    """
    names = []
    for row in rows:
        if row["source"] != "?" and row["source"] not in names:
            names.append(row["source"])
    names.sort(key=node_order)

    present = approaches_in(rows)
    plan = {}
    for approach in present:
        plan[approach] = {}
        for source in names:
            data_approach = approach
            if source == "M" and "1" in present:
                data_approach = "1"      # then the master's packets were measured only in approach 1

            # delays[number] = list of the delays at the units that must hear this slot
            delays = {}
            must_hear = []
            for row in rows:
                if row["approach"] != data_approach or row["source"] != source:
                    continue
                if row["receiver"] == source or path_type(row["path"]) == "direct":
                    continue
                if row["receiver"] not in must_hear:
                    must_hear.append(row["receiver"])
                if row["status"] == "ok":
                    packet_number = row["number"]
                    if packet_number not in delays:
                        delays[packet_number] = []
                    delays[packet_number].append(number(row["latency_last_ms"]))

            worst = []      # per packet: the delay of the last unit that got it
            for packet_number in delays:
                if len(delays[packet_number]) == len(must_hear):
                    worst.append(max(delays[packet_number]))
            if len(worst) == 0:
                continue
            worst.sort()

            typical = percentile(worst, 50)
            needed = percentile(worst, config.PLAN_PERCENTILE)
            slot = math.ceil(needed + config.PLAN_MARGIN_MS)
            plan[approach][source] = {
                "must_hear": " ".join(must_hear),
                "packets": len(worst),
                "typical_ms": round(typical, 1),
                "jitter_ms": round(needed - typical, 1),
                "margin_ms": config.PLAN_MARGIN_MS,
                "guard_ms": round(slot - typical, 1),     # guard interval = slot - typical delay
                "slot_ms": slot,
            }
    return plan, names


def tdma_summary(rows):
    """For every approach and slot: packets in slot / late / lost, and the send error."""
    table = []
    for approach in ["1", "2"]:
        names = []
        for row in rows:
            if row["approach"] == approach and row["source"] != "?" and row["source"] not in names:
                names.append(row["source"])
        names.sort(key=node_order)
        for source in names:
            counts = {"ok": 0, "late": 0, "lost": 0}
            send_errors = []
            slot_ms = None
            for row in rows:
                if row["approach"] != approach or row["source"] != source:
                    continue
                if row["receiver"] == source:
                    continue                     # echo
                if row["status"] in counts:
                    counts[row["status"]] = counts[row["status"]] + 1
                if row.get("send_error_ms", "") != "":
                    send_errors.append(number(row["send_error_ms"]))
                slot_ms = row.get("slot_ms", slot_ms)
            total = counts["ok"] + counts["late"] + counts["lost"]
            line = {"approach": approach, "slot": source, "slot_ms": slot_ms,
                    "expected": total, "in_slot": counts["ok"], "late": counts["late"],
                    "lost": counts["lost"]}
            if total > 0:
                line["in_slot_percent"] = round(100 * counts["ok"] / total, 2)
            if len(send_errors) > 0:
                send_errors.sort()
                line["send_error_p99_ms"] = round(percentile(send_errors, 99), 3)
                line["send_error_max_ms"] = round(send_errors[-1], 3)
            table.append(line)
    return table


# =====================================================================
#   Saving and printing tables
# =====================================================================

def save_table(table, path):
    columns = []
    for line in table:
        for field in line:
            if field not in columns:
                columns.append(field)
    file = open(path, "w", newline="")
    writer = csv.DictWriter(file, fieldnames=columns, restval="")
    writer.writeheader()
    for line in table:
        writer.writerow(line)
    file.close()


def print_table(table, columns):
    widths = []
    for column in columns:
        width = max(10, len(column) + 2)
        for line in table:
            width = max(width, len(str(line.get(column, ""))) + 2)
        widths.append(width)
    header = ""
    for i in range(len(columns)):
        header = header + columns[i].rjust(widths[i])
    print(header)
    for line in table:
        text = ""
        for i in range(len(columns)):
            value = line.get(columns[i], "")
            text = text + str(value).rjust(widths[i])
        print(text)


# =====================================================================
#   Graphs
# =====================================================================

def style(ax):
    for side in ["top", "right", "left"]:
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color("#bbbbbb")
    ax.tick_params(colors=TEXT_LIGHT, labelsize=9)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def graph_latency_by_path(rows, table, path):
    approaches = approaches_in(rows)
    figure, axes = plt.subplots(1, len(approaches), figsize=(6 * len(approaches) + 1, 6),
                                sharex=True, squeeze=False)
    for i in range(len(approaches)):
        approach = approaches[i]
        ax = axes[0][i]
        paths = []
        for line in table:
            if line["approach"] == approach and line["received"] > 0:
                paths.append(line["path"])
        paths.reverse()                       # first path at the top
        data = []
        colors = []
        for p in paths:
            data.append(delays_of(rows, approach, p))
            colors.append(TYPE_COLOR[path_type(p)])
        if len(data) > 0:
            boxes = ax.boxplot(data, vert=False, whis=(1, 99), patch_artist=True, widths=0.6,
                               flierprops={"marker": "o", "markersize": 2.5,
                                           "markerfacecolor": TEXT_LIGHT, "markeredgewidth": 0})
            for j in range(len(colors)):
                boxes["boxes"][j].set_facecolor(colors[j])
                boxes["boxes"][j].set_edgecolor(colors[j])
                boxes["medians"][j].set_color("white")
                boxes["medians"][j].set_linewidth(2)
            for part in ["whiskers", "caps"]:
                for item in boxes[part]:
                    item.set_color(TEXT_LIGHT)
            ax.set_yticks(range(1, len(paths) + 1))
            ax.set_yticklabels(paths, color=TEXT)
        style(ax)
        if approach == "1":
            ax.set_title("Approach 1 - no relay", color=TEXT, loc="left", fontsize=11)
        else:
            ax.set_title("Approach 2 - master relays", color=TEXT, loc="left", fontsize=11)
        ax.set_xlabel("delay until the last byte arrived (ms)", color=TEXT_LIGHT)

    legend = []
    for t in TYPE_ORDER:
        for line in table:
            if line["type"] == t:
                legend.append(Patch(color=TYPE_COLOR[t], label=TYPE_TEXT[t]))
                break
    figure.legend(handles=legend, loc="lower center", ncol=len(legend), frameon=False, fontsize=9)
    figure.suptitle("Delay of every path   (box = 25%-75%, line = median, whiskers = 1%-99%)",
                    color=TEXT, fontsize=12, x=0.01, ha="left")
    figure.tight_layout(rect=(0, 0.06, 1, 0.95))
    figure.savefig(path, dpi=150)
    plt.close(figure)


def graph_exceedance(rows, path):
    approaches = approaches_in(rows)
    figure, axes = plt.subplots(1, len(approaches), figsize=(6 * len(approaches) + 1, 5),
                                sharey=True, squeeze=False)
    target = (100 - config.PLAN_PERCENTILE) / 100
    for i in range(len(approaches)):
        approach = approaches[i]
        ax = axes[0][i]
        for t in ["down", "up", "relay"]:
            delays = []
            for row in rows:
                if row["approach"] == approach and row["status"] == "ok" and path_type(row["path"]) == t:
                    delays.append(number(row["latency_last_ms"]))
            if len(delays) == 0:
                continue
            delays.sort()
            n = len(delays)
            chance = []
            for k in range(n):
                chance.append((n - k) / n)     # part of the packets with delay >= this value
            ax.step(delays, chance, where="post", color=TYPE_COLOR[t], linewidth=2, label=TYPE_TEXT[t])
            value = percentile(delays, config.PLAN_PERCENTILE)
            ax.plot([value], [target], marker="o", markersize=7, color=TYPE_COLOR[t],
                    markeredgecolor="white", markeredgewidth=2)
            ax.annotate(f"{value:.0f} ms", (value, target), textcoords="offset points",
                        xytext=(6, 6), color=TEXT, fontsize=9)
        ax.set_yscale("log")
        ax.axhline(target, color=TEXT_LIGHT, linewidth=1, linestyle="--")
        ax.text(ax.get_xlim()[0], target, f"  1 in {round(1 / target)} packets", color=TEXT_LIGHT,
                fontsize=9, va="bottom")
        style(ax)
        ax.grid(axis="y", color=GRID, linewidth=0.8)
        if approach == "1":
            ax.set_title("Approach 1 - no relay", color=TEXT, loc="left", fontsize=11)
        else:
            ax.set_title("Approach 2 - master relays", color=TEXT, loc="left", fontsize=11)
        ax.set_xlabel("delay X (ms)", color=TEXT_LIGHT)
        ax.legend(frameon=False, fontsize=9, loc="upper right")
    axes[0][0].set_ylabel("part of the packets with delay >= X", color=TEXT_LIGHT)
    figure.suptitle(f"How long must a slot be?   The dot = the delay that only "
                    f"{100 - config.PLAN_PERCENTILE:g}% of the packets pass",
                    color=TEXT, fontsize=12, x=0.01, ha="left")
    figure.tight_layout(rect=(0, 0, 1, 0.94))
    figure.savefig(path, dpi=150)
    plt.close(figure)


def graph_frame_plan(plan, names, path):
    approaches = list(plan.keys())
    figure, ax = plt.subplots(figsize=(12, 1.2 + 1.0 * len(approaches)))
    y_positions = {}
    for i in range(len(approaches)):
        y_positions[approaches[i]] = len(approaches) - 1 - i
    biggest = 0
    for approach in approaches:
        left = 0
        y = y_positions[approach]
        for k in range(len(names)):
            name = names[k]
            if name not in plan[approach]:
                continue
            slot = plan[approach][name]
            color = SERIES[k % len(SERIES)]
            typical = slot["typical_ms"]
            ax.barh(y, typical, left=left, height=0.6, color=color,
                    edgecolor="white", linewidth=2)
            ax.barh(y, slot["slot_ms"] - typical, left=left + typical, height=0.6, color=color,
                    alpha=0.35, edgecolor="white", linewidth=2)
            ax.text(left + slot["slot_ms"] / 2, y, f"{name}\n{slot['slot_ms']} ms",
                    ha="center", va="center", color=TEXT, fontsize=9)
            left = left + slot["slot_ms"]
        ax.text(left + 5, y, f"frame = {left} ms", va="center", color=TEXT, fontsize=10)
        biggest = max(biggest, left)
    labels = {"1": "Approach 1\nno relay", "2": "Approach 2\nmaster relays"}
    ax.set_yticks(list(y_positions.values()))
    ax.set_yticklabels([labels[a] for a in y_positions], color=TEXT)
    ax.set_xlim(0, biggest * 1.18)
    ax.set_xlabel("time inside the frame (ms)", color=TEXT_LIGHT)
    style(ax)
    legend = [Patch(color="#888888", label="typical delay (median)"),
              Patch(color="#888888", alpha=0.35,
                    label=f"jitter up to {config.PLAN_PERCENTILE:g}% + margin {config.PLAN_MARGIN_MS} ms")]
    ax.legend(handles=legend, frameon=False, fontsize=9, loc="upper center",
              bbox_to_anchor=(0.5, -0.32), ncol=2)
    ax.set_title("The TDMA frame of each approach, to scale", color=TEXT, loc="left", fontsize=12)
    figure.tight_layout()
    figure.savefig(path, dpi=150)
    plt.close(figure)


def graph_latency_over_time(rows, path):
    approaches = approaches_in(rows)
    figure, axes = plt.subplots(len(approaches), 3, figsize=(13, 3 * len(approaches) + 0.6),
                                sharex=True, sharey=True, squeeze=False)
    for i in range(len(approaches)):
        approach = approaches[i]
        for j in range(3):
            t = ["down", "up", "relay"][j]
            ax = axes[i][j]
            xs = []
            ys = []
            for row in rows:
                if row["approach"] == approach and row["status"] == "ok" and path_type(row["path"]) == t:
                    xs.append(number(row["number"]))
                    ys.append(number(row["latency_last_ms"]))
            ax.scatter(xs, ys, s=5, color=TYPE_COLOR[t], alpha=0.6, linewidths=0)
            style(ax)
            ax.grid(axis="y", color=GRID, linewidth=0.8)
            ax.set_title(f"approach {approach}: {TYPE_TEXT[t]}", color=TEXT, fontsize=9, loc="left")
            if len(xs) == 0:
                ax.text(0.5, 0.5, "no data", transform=ax.transAxes, ha="center", color=TEXT_LIGHT)
    for j in range(3):
        axes[len(approaches) - 1][j].set_xlabel("packet number", color=TEXT_LIGHT)
    for i in range(len(approaches)):
        axes[i][0].set_ylabel("delay (ms)", color=TEXT_LIGHT)
    figure.suptitle("Is the delay stable during the run?", color=TEXT, fontsize=12, x=0.01, ha="left")
    figure.tight_layout(rect=(0, 0, 1, 0.95))
    figure.savefig(path, dpi=150)
    plt.close(figure)


def graph_tdma_arrivals(rows, path):
    approaches = approaches_in(rows)
    figure, axes = plt.subplots(len(approaches), 1, figsize=(14, 4 * len(approaches) + 0.5),
                                squeeze=False)
    for i in range(len(approaches)):
        approach = approaches[i]
        ax = axes[i][0]

        # the slots of this run: name -> length
        slot_ms = {}
        for row in rows:
            if row["approach"] == approach and row["source"] != "?" and row.get("slot_ms", "") != "":
                slot_ms[row["source"]] = number(row["slot_ms"])
        names = sorted(slot_ms.keys(), key=node_order)

        # shade every slot and write its name on top
        left = 0
        for k in range(len(names)):
            width = slot_ms[names[k]]
            if k % 2 == 0:
                ax.axvspan(left, left + width, color="#f2f2f2", linewidth=0)
            ax.text(left + width / 2, 1.01, f"slot {names[k]}", transform=ax.get_xaxis_transform(),
                    ha="center", va="bottom", color=TEXT, fontsize=9)
            left = left + width
        frame_ms = left

        # one row per path (sender -> receiver), in slot order
        paths = []
        for row in rows:
            if row["approach"] == approach and row["source"] != "?" and row["receiver"] != row["source"]:
                if row["path"] not in paths:
                    paths.append(row["path"])
        paths.sort(key=lambda p: (node_order(p.split("->")[0]), node_order(p.split("->")[-1])))
        y_of = {}
        for k in range(len(paths)):
            y_of[paths[k]] = len(paths) - k

        for status, color, marker, label in [("ok", SERIES[0], "o", "arrived in its slot"),
                                             ("late", LATE_COLOR, "x", "late (after its slot ended)")]:
            xs = []
            ys = []
            for row in rows:
                if row["approach"] == approach and row["status"] == status and row["path"] in y_of:
                    xs.append(number(row["offset_in_frame_ms"]))
                    ys.append(y_of[row["path"]])
            if len(xs) > 0:
                ax.scatter(xs, ys, s=12, color=color, marker=marker, alpha=0.5, linewidths=1,
                           label=f"{label} ({len(xs)})")
        ax.set_yticks(list(y_of.values()))
        ax.set_yticklabels(list(y_of.keys()), color=TEXT, fontsize=8)
        ax.set_xlim(0, frame_ms * 1.05)
        style(ax)
        ax.set_xlabel("arrival time inside the frame (ms)", color=TEXT_LIGHT)
        if approach == "1":
            ax.set_title("Approach 1 - no relay", color=TEXT, loc="left", fontsize=11, pad=16)
        else:
            ax.set_title("Approach 2 - master relays", color=TEXT, loc="left", fontsize=11, pad=16)
        ax.legend(frameon=False, fontsize=9, loc="upper left", bbox_to_anchor=(1.01, 1.0))
    figure.suptitle("TDMA test: when did every packet arrive inside the frame?",
                    color=TEXT, fontsize=12, x=0.01, ha="left")
    figure.tight_layout(rect=(0, 0, 1, 0.96))
    figure.savefig(path, dpi=150)
    plt.close(figure)



# =====================================================================
#   Packet size, guard interval and baud rate
# =====================================================================

def delays_by(rows, keep):
    """Delays (ms, last byte) of the arrived packets for which keep(row) is True, sorted."""
    delays = []
    for row in rows:
        if row["status"] == "ok" and keep(row):
            delays.append(number(row["latency_last_ms"]))
    delays.sort()
    return delays


def sizes_summary(rows):
    """For every packet size and path type: median and p99.9 of the delay.
    down and up come from approach 1, relay from approach 2."""
    sizes = []
    for row in rows:
        size = int(number(row["packet_size"]))
        if size not in sizes:
            sizes.append(size)
    sizes.sort()

    present = approaches_in(rows)
    table = []
    for size in sizes:
        for t in ["down", "up", "relay"]:
            approach = "2"
            if t != "relay" and "1" in present:
                approach = "1"
            delays = delays_by(rows, lambda r: int(number(r["packet_size"])) == size
                               and r["approach"] == approach and r["path"] != "?"
                               and path_type(r["path"]) == t)
            if len(delays) == 0:
                continue
            table.append({"packet_size": size, "type": t, "packets": len(delays),
                          "median_ms": round(percentile(delays, 50), 1),
                          "p99.9_ms": round(percentile(delays, 99.9), 1)})
    return table


def graph_packet_size(table, baud, path):
    figure, ax = plt.subplots(figsize=(10, 5.5))
    sizes = []
    for line in table:
        if line["packet_size"] not in sizes:
            sizes.append(line["packet_size"])
    sizes.sort()

    # What the serial line alone costs: the packet goes out of one PC and into another.
    uart = []
    for size in sizes:
        uart.append(2 * size * 10 / baud * 1000)
    ax.plot(sizes, uart, color=TEXT_LIGHT, linestyle="--", linewidth=1.5,
            label=f"serial line alone (2 x size x 10 bits / {baud} baud)")

    for t in ["down", "up", "relay"]:
        xs = []
        medians = []
        tops = []
        for line in table:
            if line["type"] == t:
                xs.append(line["packet_size"])
                medians.append(line["median_ms"])
                tops.append(line["p99.9_ms"] - line["median_ms"])
        if len(xs) == 0:
            continue
        ax.errorbar(xs, medians, yerr=[[0] * len(xs), tops], color=TYPE_COLOR[t], marker="o",
                    markersize=7, linewidth=2, capsize=4, label=TYPE_TEXT[t])
    style(ax)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_xticks(sizes)
    ax.set_xlabel("packet size (bytes)", color=TEXT_LIGHT)
    ax.set_ylabel("delay (ms)", color=TEXT_LIGHT)
    ax.set_ylim(bottom=0)
    ax.legend(frameon=False, fontsize=9, loc="upper left")
    ax.set_title("Delay as a function of the packet size   (dot = median, bar up to 99.9%)",
                 color=TEXT, loc="left", fontsize=12)
    figure.tight_layout()
    figure.savefig(path, dpi=150)
    plt.close(figure)


def guard_summary(rows):
    """For every guard factor and approach: frame length, packets late or lost, throughput.
    The echo (a slave hearing its own packet back) is not counted."""
    keys = []
    for row in rows:
        if row["source"] == "?":
            continue
        key = (number(row["guard_factor"]), row["approach"])
        if key not in keys:
            keys.append(key)
    keys.sort()

    table = []
    for factor, approach in keys:
        counts = {"ok": 0, "late": 0, "lost": 0}
        frame_ms = None
        slots = []
        for row in rows:
            if row["source"] == "?" or row["receiver"] == row["source"]:
                continue
            if number(row["guard_factor"]) != factor or row["approach"] != approach:
                continue
            if row["status"] in counts:
                counts[row["status"]] = counts[row["status"]] + 1
            if row.get("frame_ms", "") != "":
                frame_ms = number(row["frame_ms"])
            if row["source"] not in slots:
                slots.append(row["source"])
        total = counts["ok"] + counts["late"] + counts["lost"]
        if total == 0 or frame_ms is None:
            continue
        table.append({"guard_factor": factor, "approach": approach, "frame_ms": frame_ms,
                      "expected": total, "in_slot": counts["ok"], "late": counts["late"],
                      "lost": counts["lost"],
                      "late_or_lost_percent": round(100 * (counts["late"] + counts["lost"]) / total, 2),
                      "packets_per_second": round(len(slots) / (frame_ms / 1000), 2)})
    return table


def graph_guard_sweep(table, path):
    figure, axes = plt.subplots(1, 2, figsize=(12, 5))
    colors = {"1": SERIES[0], "2": SERIES[1]}
    names = {"1": "approach 1 - no relay", "2": "approach 2 - master relays"}
    for approach in ["1", "2"]:
        xs = []
        late = []
        speed = []
        for line in table:
            if line["approach"] == approach:
                xs.append(100 * line["guard_factor"])
                late.append(line["late_or_lost_percent"])
                speed.append(line["packets_per_second"])
        if len(xs) == 0:
            continue
        axes[0].plot(xs, late, color=colors[approach], marker="o", markersize=7, linewidth=2,
                     label=names[approach])
        axes[1].plot(xs, speed, color=colors[approach], marker="o", markersize=7, linewidth=2,
                     label=names[approach])
    for ax in axes:
        style(ax)
        ax.grid(axis="y", color=GRID, linewidth=0.8)
        ax.axvline(100, color=TEXT_LIGHT, linewidth=1, linestyle="--")
        ax.set_xlabel("guard interval used (% of the planned guard)", color=TEXT_LIGHT)
        ax.legend(frameon=False, fontsize=9)
        ax.set_ylim(bottom=0)
    axes[0].text(101, axes[0].get_ylim()[1] * 0.95, " planned", color=TEXT_LIGHT, fontsize=9, va="top")
    axes[0].set_ylabel("packets late or lost (%)", color=TEXT_LIGHT)
    axes[0].set_title("Smaller guard -> more late packets", color=TEXT, loc="left", fontsize=11)
    axes[1].set_ylabel("packets per second (whole network)", color=TEXT_LIGHT)
    axes[1].set_title("Smaller guard -> shorter frame -> more packets per second",
                      color=TEXT, loc="left", fontsize=11)
    figure.suptitle("The guard interval trade-off", color=TEXT, fontsize=12, x=0.01, ha="left")
    figure.tight_layout(rect=(0, 0, 1, 0.94))
    figure.savefig(path, dpi=150)
    plt.close(figure)


def baud_summary():
    """The newest paths run at every baud rate: median and p99.9 of every path type."""
    folder = get_data_folder()
    files = glob.glob(os.path.join(folder, "paths_*.csv"))
    files.sort()
    newest = {}                               # baud -> newest file at that baud
    for file_path in files:
        rows = read_csv(file_path)
        if len(rows) > 0:
            newest[int(number(rows[0]["baud"]))] = file_path

    table = []
    for baud in sorted(newest.keys()):
        rows = read_csv(newest[baud])
        present = approaches_in(rows)
        for t in ["down", "up", "relay"]:
            approach = "2"
            if t != "relay" and "1" in present:
                approach = "1"
            delays = delays_by(rows, lambda r: r["approach"] == approach and r["path"] != "?"
                               and path_type(r["path"]) == t)
            if len(delays) == 0:
                continue
            table.append({"baud": baud, "type": t, "packets": len(delays),
                          "median_ms": round(percentile(delays, 50), 1),
                          "p99.9_ms": round(percentile(delays, 99.9), 1),
                          "file": os.path.basename(newest[baud])})
    return table


def graph_baud(table, path):
    bauds = []
    for line in table:
        if line["baud"] not in bauds:
            bauds.append(line["baud"])
    bauds.sort()
    figure, ax = plt.subplots(figsize=(10, 5))
    width = 0.8 / 3
    for k in range(3):
        t = ["down", "up", "relay"][k]
        for i in range(len(bauds)):
            for line in table:
                if line["baud"] == bauds[i] and line["type"] == t:
                    x = i + (k - 1) * width
                    ax.errorbar([x], [line["median_ms"]],
                                yerr=[[0], [line["p99.9_ms"] - line["median_ms"]]],
                                color=TYPE_COLOR[t], marker="o", markersize=8, capsize=4,
                                linewidth=2, label=TYPE_TEXT[t] if i == 0 else None)
                    ax.annotate(f"{line['median_ms']:.0f}", (x, line["median_ms"]),
                                textcoords="offset points", xytext=(8, -4), fontsize=8, color=TEXT)
    style(ax)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_xticks(range(len(bauds)))
    ax.set_xticklabels([f"{b} baud" for b in bauds], color=TEXT)
    ax.set_ylabel("delay (ms)", color=TEXT_LIGHT)
    ax.set_ylim(bottom=0)
    ax.legend(frameon=False, fontsize=9)
    ax.set_title("Delay at every baud rate   (dot = median, bar up to 99.9%)",
                 color=TEXT, loc="left", fontsize=12)
    figure.tight_layout()
    figure.savefig(path, dpi=150)
    plt.close(figure)


def extra_experiments(report_folder):
    """Graphs 6-8: packet size, guard sweep and baud rate (each only if its data exists)."""
    sizes_file = find_file("sizes", None)
    if sizes_file is not None:
        print(f"\nSizes results: {sizes_file}")
        rows = read_csv(sizes_file)
        table = sizes_summary(rows)
        print("=== Delay per packet size (ms) ===")
        print_table(table, ["packet_size", "type", "packets", "median_ms", "p99.9_ms"])
        save_table(table, os.path.join(report_folder, "sizes_summary.csv"))
        graph_packet_size(table, int(number(rows[0]["baud"])),
                          os.path.join(report_folder, "6_packet_size.png"))

    guard_file = find_file("guard", None)
    if guard_file is not None:
        print(f"\nGuard results: {guard_file}")
        table = guard_summary(read_csv(guard_file))
        print("=== Guard interval trade-off ===")
        print_table(table, ["guard_factor", "approach", "frame_ms", "expected", "late",
                            "lost", "late_or_lost_percent", "packets_per_second"])
        save_table(table, os.path.join(report_folder, "guard_summary.csv"))
        graph_guard_sweep(table, os.path.join(report_folder, "7_guard_sweep.png"))

    table = baud_summary()
    bauds = []
    for line in table:
        if line["baud"] not in bauds:
            bauds.append(line["baud"])
    if len(bauds) >= 2:
        print("\n=== Delay per baud rate (ms) ===")
        print_table(table, ["baud", "type", "packets", "median_ms", "p99.9_ms", "file"])
        save_table(table, os.path.join(report_folder, "baud_summary.csv"))
        graph_baud(table, os.path.join(report_folder, "8_baud_rate.png"))
    else:
        print("\n(Baud comparison: paths runs at only one baud rate so far.)")



# =====================================================================
#   Timing diagram and start-up
# =====================================================================

def draw_timing(ax, rows, frames, title):
    """A timing diagram of the given frames.
    Top rows: every sender - a bar from sending until the last unit that must hear it got it.
    Bottom rows: every receiver - a mark when each packet arrived.
    Background: the slots (from the rows' slot_start_s / slot_ms)."""
    keep = []
    for row in rows:
        if row.get("frame", "") == "" or int(number(row["frame"])) not in frames:
            continue
        if row.get("time_last_s", "") == "":
            continue
        keep.append(row)
    if len(keep) == 0:
        ax.text(0.5, 0.5, "no data", transform=ax.transAxes, ha="center", color=TEXT_LIGHT)
        return

    names = []
    slot_ms = {}
    for row in keep:
        if row["source"] != "?":
            if row["source"] not in names:
                names.append(row["source"])
            if row.get("slot_ms", "") != "":
                slot_ms[row["source"]] = number(row["slot_ms"])
    names.sort(key=node_order)
    receivers = []
    for row in keep:
        if row["receiver"] not in receivers:
            receivers.append(row["receiver"])
    receivers.sort(key=node_order)

    first = min(frames)
    frame_start = None
    for row in keep:
        if int(number(row["frame"])) == first and row.get("frame_start_s", "") != "":
            frame_start = number(row["frame_start_s"])
            break
    if frame_start is None:
        frame_start = min(number(r["time_last_s"]) for r in keep)
    frame_ms = 0
    for name in names:
        frame_ms = frame_ms + slot_ms.get(name, 0)

    def x_of(t):
        return (t - frame_start) * 1000

    # Rows of the picture: senders on top, receivers below.
    y_of = {}
    labels = []
    position = len(names) + len(receivers) + 0.5
    for name in names:
        y_of[("tx", name)] = position
        labels.append((position, f"{name} sends"))
        position = position - 1
    position = position - 0.5
    for name in receivers:
        y_of[("rx", name)] = position
        labels.append((position, f"{name} receives"))
        position = position - 1

    # Background: the slots of every frame.
    for f in range(len(frames)):
        left = f * frame_ms
        for k in range(len(names)):
            width = slot_ms.get(names[k], 0)
            if k % 2 == 0:
                ax.axvspan(left, left + width, color="#f0f0f0", linewidth=0)
            if f == 0:
                ax.text(left + width / 2, 1.01, f"slot {names[k]}", transform=ax.get_xaxis_transform(),
                        ha="center", va="bottom", color=TEXT, fontsize=8)
            left = left + width
        ax.axvline(f * frame_ms, color=TEXT_LIGHT, linewidth=1)

    # Senders: one bar per packet.
    packets = {}
    for row in keep:
        if row["source"] == "?" or row["receiver"] == row["source"] or row.get("time_send_s", "") == "":
            continue
        key = (row["source"], row["number"])
        if key not in packets:
            packets[key] = {"start": number(row["time_send_s"]), "end": number(row["time_last_s"]),
                            "bad": False}
        packets[key]["end"] = max(packets[key]["end"], number(row["time_last_s"]))
        if row["status"] in ["late", "out_of_slot"]:
            packets[key]["bad"] = True
    for (source, packet_number), packet in packets.items():
        color = SERIES[names.index(source) % len(SERIES)]
        edge = LATE_COLOR if packet["bad"] else color
        ax.barh(y_of[("tx", source)], x_of(packet["end"]) - x_of(packet["start"]),
                left=x_of(packet["start"]), height=0.55, color=color, alpha=0.75,
                edgecolor=edge, linewidth=2 if packet["bad"] else 0.5)

    # Receivers: a mark when each packet arrived.
    for row in keep:
        y = y_of[("rx", row["receiver"])]
        x = x_of(number(row["time_last_s"]))
        if row["status"] == "corrupt":
            ax.scatter([x], [y], marker="x", s=40, color=TEXT, linewidths=1.5, zorder=3)
        elif row["receiver"] != row["source"]:
            color = SERIES[names.index(row["source"]) % len(SERIES)]
            marker = "v"
            if row["status"] in ["late", "out_of_slot"]:
                ax.scatter([x], [y], marker="o", s=70, facecolors="none", edgecolors=LATE_COLOR,
                           linewidths=1.5, zorder=3)
            ax.scatter([x], [y], marker=marker, s=30, color=color, zorder=4)

    ax.set_yticks([p for p, _ in labels])
    ax.set_yticklabels([t for _, t in labels], color=TEXT, fontsize=8)
    ax.set_xlim(-frame_ms * 0.02, len(frames) * frame_ms * 1.02)
    ax.set_xlabel("time (ms) from the start of the first frame shown", color=TEXT_LIGHT)
    style(ax)
    ax.set_title(title, color=TEXT, loc="left", fontsize=11, pad=16)


def timing_legend(figure):
    legend = [Patch(color="#999999", alpha=0.75, label="bar = from sending until the last unit got it"),
              plt.Line2D([], [], marker="v", linestyle="", color="#999999", label="arrival at a receiver"),
              plt.Line2D([], [], marker="o", linestyle="", markerfacecolor="none",
                         markeredgecolor=LATE_COLOR, label="outside its slot"),
              plt.Line2D([], [], marker="x", linestyle="", color=TEXT, label="corrupt (collision)")]
    figure.legend(handles=legend, loc="lower center", ncol=4, frameon=False, fontsize=9)


def graph_timing_diagram(rows, path):
    """Graph 9: three frames in a row from the middle of every tdma run."""
    approaches = approaches_in(rows)
    figure, axes = plt.subplots(len(approaches), 1, figsize=(14, 4.2 * len(approaches) + 0.8),
                                squeeze=False)
    for i in range(len(approaches)):
        approach = approaches[i]
        frames_found = []
        for row in rows:
            if row["approach"] == approach and row.get("frame", "") != "":
                frame = int(number(row["frame"]))
                if frame not in frames_found:
                    frames_found.append(frame)
        frames_found.sort()
        middle = frames_found[len(frames_found) // 2] if len(frames_found) > 0 else 0
        frames = [middle, middle + 1, middle + 2]
        my_rows = []
        for row in rows:
            if row["approach"] == approach:
                my_rows.append(row)
        name = "Approach 1 - no relay" if approach == "1" else "Approach 2 - master relays"
        draw_timing(axes[i][0], my_rows, frames, f"{name}: frames {frames[0]}-{frames[-1]}")
    figure.suptitle("TDMA timing diagram: every unit sends in its own slot, every packet arrives before "
                    "its slot ends", color=TEXT, fontsize=12, x=0.01, ha="left")
    timing_legend(figure)
    figure.tight_layout(rect=(0, 0.05, 1, 0.95))
    figure.savefig(path, dpi=150)
    plt.close(figure)


def smallest_guard():
    """The smallest guard interval (ms) in the approach 2 slot plan, or None."""
    plan_file = os.path.join(get_data_folder(), config.SLOT_PLAN_FILE)
    if not os.path.exists(plan_file):
        return None
    file = open(plan_file)
    plan = json.load(file)
    file.close()
    if "2" not in plan or "typical" not in plan or "2" not in plan["typical"]:
        return None
    guards = []
    for name in plan["2"]:
        guards.append(plan["2"][name] - plan["typical"]["2"][name])
    return min(guards)


def startup_summary(sync_rows, rows, guard):
    """For every mode: the biggest clock error at the start and at the end, the frame
    from which it stays inside the guard interval, and packets in slot."""
    modes = []
    for row in sync_rows:
        if row["mode"] not in modes:
            modes.append(row["mode"])

    table = []
    for mode in modes:
        worst = {}                                  # frame -> biggest |error| of the slaves
        for row in sync_rows:
            if row["mode"] == mode and row["node"] != "M":
                frame = int(number(row["frame"]))
                error = abs(number(row["clock_error_ms"]))
                worst[frame] = max(worst.get(frame, 0), error)
        frames = sorted(worst.keys())
        if len(frames) == 0:
            continue
        converged = None
        if guard is not None:
            for k in range(len(frames)):
                stays = True
                for later in frames[k:]:
                    if worst[later] >= guard:
                        stays = False
                        break
                if stays:
                    converged = frames[k]
                    break

        def in_slot_percent(frame_list):
            good = 0
            total = 0
            for row in rows:
                if row["mode"] != mode or row.get("frame", "") == "":
                    continue
                if int(number(row["frame"])) not in frame_list:
                    continue
                if row["status"] == "corrupt" or row["receiver"] != row["source"]:
                    total = total + 1
                    if row["status"] == "in_slot":
                        good = good + 1
            if total == 0:
                return ""
            return round(100 * good / total, 1)

        table.append({"mode": mode,
                      "error_start_ms": round(worst[frames[0]], 1),
                      "error_end_ms": round(worst[frames[-1]], 1),
                      "guard_ms": round(guard, 1) if guard is not None else "",
                      "converged_frame": converged if converged is not None else "never",
                      "in_slot_first_10_percent": in_slot_percent(frames[:10]),
                      "in_slot_last_10_percent": in_slot_percent(frames[-10:])})
    return table


def graph_startup(sync_rows, rows, table, guard, path):
    """Graph 10: for every mode (a column) - the clock error of every slave, the biggest
    error (log scale) against the guard interval, and the packets out of slot per frame."""
    modes = []
    for line in table:
        modes.append(line["mode"])
    figure, axes = plt.subplots(3, len(modes), figsize=(6.5 * len(modes) + 1, 10),
                                sharex=True, sharey="row", squeeze=False)
    names = []
    for row in sync_rows:
        if row["node"] not in names:
            names.append(row["node"])
    names.sort(key=node_order)

    for c in range(len(modes)):
        mode = modes[c]

        # Row 1: the clock error of every slave (the master is the reference).
        ax = axes[0][c]
        if guard is not None:
            ax.axhspan(-guard, guard, color="#eeeeee", linewidth=0)
        for k in range(len(names)):
            if names[k] == "M":
                continue
            xs = []
            ys = []
            for row in sync_rows:
                if row["mode"] == mode and row["node"] == names[k]:
                    xs.append(number(row["frame"]))
                    ys.append(number(row["clock_error_ms"]))
            ax.plot(xs, ys, color=SERIES[k % len(SERIES)], linewidth=2, label=names[k])
        ax.axhline(0, color=TEXT_LIGHT, linewidth=0.8)
        style(ax)
        ax.grid(axis="y", color=GRID, linewidth=0.8)
        ax.set_title(f"mode '{mode}'", color=TEXT, loc="left", fontsize=12)
        if c == 0:
            ax.set_ylabel("clock error vs the master (ms)\ngrey band = +- guard interval",
                          color=TEXT_LIGHT)
        ax.legend(frameon=False, fontsize=8, loc="upper right")

        # Row 2: the biggest error, log scale, against the guard interval.
        ax = axes[1][c]
        worst = {}
        for row in sync_rows:
            if row["mode"] == mode and row["node"] != "M":
                frame = int(number(row["frame"]))
                worst[frame] = max(worst.get(frame, 0), abs(number(row["clock_error_ms"])))
        frames = sorted(worst.keys())
        values = []
        for frame in frames:
            values.append(max(worst[frame], 0.01))
        ax.plot(frames, values, color=SERIES[0], linewidth=2)
        ax.set_yscale("log")
        if guard is not None:
            ax.axhline(guard, color=LATE_COLOR, linewidth=1.2, linestyle="--")
            ax.text(frames[0] if frames else 0, guard, f" guard {guard:.0f} ms", color=LATE_COLOR,
                    fontsize=9, va="bottom")
        converged = table[c]["converged_frame"]
        if converged != "never":
            ax.axvline(converged, color=TEXT_LIGHT, linewidth=1)
            ax.text(converged, ax.get_ylim()[1], f" converged: frame {converged}", color=TEXT,
                    fontsize=9, va="top")
        style(ax)
        ax.grid(axis="y", color=GRID, linewidth=0.8)
        if c == 0:
            ax.set_ylabel("biggest clock error (ms, log)", color=TEXT_LIGHT)

        # Row 3: packets outside their slot or corrupt, per frame.
        ax = axes[2][c]
        bad = {}
        for row in rows:
            if row["mode"] != mode or row.get("frame", "") == "":
                continue
            if row["status"] in ["out_of_slot", "corrupt"] and row["receiver"] != row["source"]:
                frame = int(number(row["frame"]))
                bad[frame] = bad.get(frame, 0) + 1
        xs = []
        ys = []
        for frame in frames:
            xs.append(frame)
            ys.append(bad.get(frame, 0))
        ax.bar(xs, ys, color=LATE_COLOR, alpha=0.6, width=0.8)
        style(ax)
        ax.grid(axis="y", color=GRID, linewidth=0.8)
        ax.set_xlabel("frame number", color=TEXT_LIGHT)
        if c == 0:
            ax.set_ylabel("packets out of slot\nor corrupt, per frame", color=TEXT_LIGHT)

    figure.suptitle("Start-up and stabilization: random clocks at the start, then (with correction) "
                    "the clocks converge and the packets land in their slots",
                    color=TEXT, fontsize=12, x=0.01, ha="left")
    figure.tight_layout(rect=(0, 0, 1, 0.96))
    figure.savefig(path, dpi=150)
    plt.close(figure)


def graph_startup_timing(rows, mode, path):
    """Graph 11: timing diagram of the first and the last frames of one mode."""
    frames = []
    my_rows = []
    for row in rows:
        if row["mode"] == mode and row.get("frame", "") != "":
            my_rows.append(row)
            frame = int(number(row["frame"]))
            if frame not in frames:
                frames.append(frame)
    frames.sort()
    if len(frames) < 6:
        return False
    figure, axes = plt.subplots(2, 1, figsize=(14, 9.5))
    start_frames = [frames[1], frames[2], frames[3]]
    end_frames = [frames[-4], frames[-3], frames[-2]]
    draw_timing(axes[0], my_rows, start_frames,
                f"Start (frames {start_frames[0]}-{start_frames[-1]}): clocks not synchronized")
    draw_timing(axes[1], my_rows, end_frames,
                f"End (frames {end_frames[0]}-{end_frames[-1]}): after the clock correction")
    figure.suptitle(f"Start-up, mode '{mode}': the slots are drawn by the master's clock",
                    color=TEXT, fontsize=12, x=0.01, ha="left")
    timing_legend(figure)
    figure.tight_layout(rect=(0, 0.04, 1, 0.95))
    figure.savefig(path, dpi=150)
    plt.close(figure)
    return True


def startup_experiment(report_folder):
    """Graphs 10-11 from the newest startup_*.csv and sync_*.csv."""
    startup_file = find_file("startup", None)
    sync_file = find_file("sync", None)
    if startup_file is None or sync_file is None:
        return
    print(f"\nStartup results: {startup_file}")
    rows = read_csv(startup_file)
    sync_rows = read_csv(sync_file)
    guard = smallest_guard()
    table = startup_summary(sync_rows, rows, guard)
    print("=== Start-up and stabilization ===")
    print_table(table, ["mode", "error_start_ms", "error_end_ms", "guard_ms", "converged_frame",
                        "in_slot_first_10_percent", "in_slot_last_10_percent"])
    save_table(table, os.path.join(report_folder, "startup_summary.csv"))
    graph_startup(sync_rows, rows, table, guard, os.path.join(report_folder, "10_startup.png"))
    modes = []
    for line in table:
        modes.append(line["mode"])
    show = "master" if "master" in modes else (modes[-1] if modes else None)
    if show is not None:
        graph_startup_timing(rows, show, os.path.join(report_folder, "11_startup_timing.png"))


# =====================================================================
#   Main
# =====================================================================

def main():
    parser = argparse.ArgumentParser(description="Analyze the characterization results.")
    parser.add_argument("--run", default=None, help="the run id, for example 20261215_101500")
    args = parser.parse_args()

    # ---------- Step 1: the paths results ----------
    paths_file = find_file("paths", args.run)
    if paths_file is None:
        print("No paths_*.csv found. First run:  python characterization.py --experiment paths")
        return
    run_id = os.path.basename(paths_file)[len("paths_"):-len(".csv")]
    print(f"Paths results: {paths_file}")
    rows = read_csv(paths_file)

    report_folder = os.path.join(get_data_folder(), f"report_{run_id}")
    os.makedirs(report_folder, exist_ok=True)

    # ---------- Step 2: statistics of every path ----------
    table = path_statistics(rows)
    print("\n=== Delay of every path (ms, last byte) ===")
    print_table(table, ["approach", "path", "received", "lost", "median_ms",
                        "p99_ms", "p99.9_ms", "max_ms", "spread_ms"])
    save_table(table, os.path.join(report_folder, "path_statistics.csv"))

    corrupt = 0
    direct = 0
    for row in rows:
        if row["status"] == "corrupt":
            corrupt = corrupt + 1
        if row["path"] != "?" and path_type(row["path"]) == "direct":
            direct = direct + 1
    print(f"\nCorrupt lines: {corrupt}.  Packets one slave heard directly from another slave: {direct}")

    # ---------- Step 3: the slot plan ----------
    plan, names = slot_plan(rows)
    plan_table = []
    for approach in plan:
        frame = 0
        for name in names:
            if name in plan[approach]:
                line = {"approach": approach, "slot": name}
                line.update(plan[approach][name])
                plan_table.append(line)
                frame = frame + plan[approach][name]["slot_ms"]
        plan_table.append({"approach": approach, "slot": "FRAME", "slot_ms": frame})
    print(f"\n=== Slot plan (slot = delay at {config.PLAN_PERCENTILE:g}% + {config.PLAN_MARGIN_MS} ms) ===")
    print_table(plan_table, ["approach", "slot", "must_hear", "packets",
                             "typical_ms", "jitter_ms", "guard_ms", "slot_ms"])
    save_table(plan_table, os.path.join(report_folder, "slot_plan.csv"))

    # The median delay of every path, for the clock correction in the startup
    # experiment (approach 2 when it was measured).
    path_delays = {}
    for line in table:
        if "median_ms" in line and (line["path"] not in path_delays or line["approach"] == "2"):
            path_delays[line["path"]] = line["median_ms"]
    plan_for_tdma = {"typical": {}, "delays": path_delays}
    for approach in plan:
        plan_for_tdma[approach] = {}
        plan_for_tdma["typical"][approach] = {}
        for name in plan[approach]:
            plan_for_tdma[approach][name] = plan[approach][name]["slot_ms"]
            plan_for_tdma["typical"][approach][name] = plan[approach][name]["typical_ms"]
    plan_file = os.path.join(get_data_folder(), config.SLOT_PLAN_FILE)
    file = open(plan_file, "w")
    json.dump(plan_for_tdma, file, indent=2)
    file.close()
    print(f"\nSlot plan for the tdma experiment saved to: {plan_file}")

    # ---------- Step 4: graphs ----------
    graph_latency_by_path(rows, table, os.path.join(report_folder, "1_latency_by_path.png"))
    graph_exceedance(rows, os.path.join(report_folder, "2_exceedance.png"))
    graph_frame_plan(plan, names, os.path.join(report_folder, "3_frame_plan.png"))
    graph_latency_over_time(rows, os.path.join(report_folder, "4_latency_over_time.png"))

    # ---------- Step 5: the tdma test, if it was run ----------
    tdma_file = find_file("tdma", args.run)
    if tdma_file is not None:
        print(f"\nTDMA results: {tdma_file}")
        tdma_rows = read_csv(tdma_file)
        summary = tdma_summary(tdma_rows)
        print("=== TDMA test: did the packets arrive inside their slot? ===")
        print_table(summary, ["approach", "slot", "slot_ms", "expected", "in_slot",
                              "late", "lost", "in_slot_percent", "send_error_max_ms"])
        save_table(summary, os.path.join(report_folder, "tdma_summary.csv"))
        graph_tdma_arrivals(tdma_rows, os.path.join(report_folder, "5_tdma_arrivals.png"))
        graph_timing_diagram(tdma_rows, os.path.join(report_folder, "9_timing_diagram.png"))

    # ---------- Step 6: packet size, guard interval, baud rate ----------
    extra_experiments(report_folder)

    # ---------- Step 7: start-up and stabilization ----------
    startup_experiment(report_folder)

    print(f"\nGraphs and tables saved in: {report_folder}")


# Run main() only when this file is run directly (python analyze.py).
if __name__ == "__main__":
    main()
