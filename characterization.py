"""
characterization.py  -  characterization experiments of the star network (Multi-Drop).
Works with 2 to 5 Paranis: one master (M) and 1 to 4 slaves (S1, S2, ...).

The two approaches that are compared:
    Approach 1 - star, no relay:   a slave's packet reaches only the master.
    Approach 2 - star with relay:  the master passes every slave packet on to all the slaves.

The experiments:
    paths         Every unit sends many packets, one at a time, at a fixed rate.
                  Every path is measured: M->S1, S1->M, S1->M->S2 ... (delay and loss).
    simultaneous  Two (or more) slaves send at the same moment.
                  Does the master get all the packets complete, or are they mixed?
    tdma          A real TDMA frame: every unit sends in its own slot.
                  Does every packet arrive before its slot ends?
                  The slot lengths come from analyze.py (data/slot_plan.json).
    sizes         The paths experiment for several packet sizes (config.SIZES_LIST).
                  How much does the delay grow with the packet size?
    guard         The tdma experiment with smaller and bigger guard intervals
                  (config.GUARD_FACTORS). How many packets are late with each one?
    startup       Start-up and stabilization: every unit gets a simulated clock with a
                  random offset and drift, and sends by its own clock. Without
                  correction the slots overlap; with correction (mode "master") the
                  clocks converge and every packet lands in its slot.

Which approaches run: config.APPROACHES (now [2], the chosen approach).

To compare baud rates: set the DIP switches of ALL the Paranis to the new speed,
then run the paths experiment with --baud (for example --baud 115200).

How to run:
    python characterization.py                       paths, simultaneous and tdma
    python characterization.py --experiment paths    only one experiment
    python characterization.py --units 3             use only 3 of the Paranis
    python characterization.py --restore             only set the master back to single mode
    python characterization.py --help                all the options

Results (in the folder "data"):
    paths_<date>_<time>.csv, simultaneous_<date>_<time>.csv, tdma_<date>_<time>.csv
    One row for every packet at every receiver.
Then run:   python analyze.py     (statistics, slot plan and graphs)
"""
import argparse
import csv
import json
import math
import os
import random
import sys
import time
from datetime import datetime

import config
from listener import Listener
from packet import make_packet, read_packet
from parani import Parani
from port_finder import find_paranis
from star import build_star, close_star


# =====================================================================
#   Command line
# =====================================================================

def read_command_line():
    """Every option that is not given takes its default from config.py."""
    parser = argparse.ArgumentParser(description="Characterization of the Multi-Drop star.")
    parser.add_argument("--experiment", default="all",
                        help="all, paths, simultaneous, tdma, sizes, guard or startup")
    parser.add_argument("--units", type=int, default=config.STAR_UNITS,
                        help="how many Paranis to use (2 to 5)")
    parser.add_argument("--count", type=int, default=config.PATHS_COUNT,
                        help="paths: packets from every unit")
    parser.add_argument("--interval", type=float, default=config.PATHS_INTERVAL,
                        help="paths: seconds between packets")
    parser.add_argument("--frames", type=int, default=config.TDMA_FRAMES,
                        help="tdma: how many frames")
    parser.add_argument("--size", type=int, default=config.PACKET_SIZE,
                        help="bytes per packet (at least 12)")
    parser.add_argument("--baud", type=int, default=config.BAUD_RATE, help="baud rate")
    parser.add_argument("--restore", action="store_true",
                        help="only set the master back to single mode, then exit")
    return parser.parse_args()


# =====================================================================
#   Opening the units
# =====================================================================

def open_units(baud_rate, how_many):
    """Find the Paranis and open them.
    Return a list [master, S1, S2, ...], or None if something failed."""
    print("Looking for Paranis on all COM ports ...")
    ports = find_paranis(baud_rate, config.PARITY, config.STOP_BITS)
    print()

    # The master goes first in the list.
    if config.STAR_MASTER_PORT is not None:
        master_port = config.STAR_MASTER_PORT.upper()
        if master_port not in ports:
            # Maybe it is still connected from a run that was stopped in the middle
            # (then it passes AT on as data). Try to bring it back, with more time.
            print(f"The master port {master_port} did not answer - trying to release it ...")
            if release_unit(master_port, baud_rate):
                print(f"  {master_port}: released, it answers AT again\n")
            else:
                print(f"The master port {master_port} (config.py) did not answer. "
                      f"Turn it off and on, then run again.")
                return None
        ports.remove(master_port)
        ports.insert(0, master_port)

    if how_many is not None:
        ports = ports[:how_many]
    if len(ports) > 5:
        print("A Multi-Drop master supports at most 4 slaves - using only the first 5 Paranis.")
        ports = ports[:5]
    if len(ports) < 2:
        print("Need at least 2 Paranis that answer AT.")
        return None

    units = []
    for i in range(len(ports)):
        if i == 0:
            name = "M"
        else:
            name = f"S{i}"
        try:
            unit = Parani(ports[i], baud_rate, config.PARITY, config.STOP_BITS, role=name)
        except Exception as error:
            print(f"Could not open {ports[i]}: {error}")
            for opened in units:
                opened.close()
            return None
        units.append(unit)

    text = ""
    for unit in units:
        text = text + f"{unit.role}={unit.port}  "
    print(f"Network: {text}\n")
    return units


def release_unit(port, baud_rate):
    """A unit that does not answer AT may still be connected (data mode).
    Send +++ and ATH, set it to single mode, and check that it answers AT."""
    try:
        unit = Parani(port, baud_rate, config.PARITY, config.STOP_BITS)
    except Exception as error:
        print(f"  {port}: cannot open ({error})")
        return False
    answered = False
    for attempt in range(2):
        unit.escape()                       # +++ : back to command mode
        unit.send_command("ATH", timeout=5)  # disconnect everything
        if unit.wait_until_alive(5):
            answered = True
            break
    if answered:
        unit.set_multi_mode(0)              # leave it in single mode, as at the start
    unit.close()
    return answered


# =====================================================================
#   Helpers
# =====================================================================

def wait_until(target_time):
    """Wait until time.perf_counter() reaches target_time, as exactly as possible:
    sleep most of the time, and check the clock in a tight loop for the last 2 ms."""
    while True:
        time_left = target_time - time.perf_counter()
        if time_left <= 0:
            return
        if time_left > 0.002:
            time.sleep(time_left - 0.002)


def ms(seconds):
    """Seconds -> milliseconds, rounded."""
    return round(seconds * 1000, 3)


def collect(listeners):
    """All the lines that all the listeners received since the last call."""
    lines = []
    for listener in listeners:
        lines = lines + listener.take_lines()
    return lines


def expected_receivers(approach, source, names):
    """Who should receive a packet from `source` in this approach."""
    slaves = names[1:]
    if source == "M":
        return slaves                  # the master always reaches all slaves
    if approach == 1:
        return ["M"]                   # a slave reaches only the master
    return ["M"] + slaves              # with relay: the master and all slaves (also the sender: echo)


def path_name(approach, source, receiver):
    """For example 'M->S1', 'S1->M', 'S1->M->S2'."""
    if receiver == "M":
        return f"{source}->M"
    if source == "M":
        return f"M->{receiver}"
    if approach == 2:
        return f"{source}->M->{receiver}"
    return f"{source}->{receiver}"     # a slave heard another slave directly - not expected


def make_rows(experiment, approach, sent, lines, names, size):
    """Turn the received lines into rows: one row per packet per receiver.

    sent - dictionary {(source, number): {"time_send": ..., other fields}}
    Packets that an expected receiver did not get become rows with status "lost"."""
    rows = []
    received_keys = set()        # (source, number, receiver) of every packet that arrived

    for line in lines:
        source, number = read_packet(line["text"], size)

        if source is None:
            if line["text"].startswith("PING"):
                continue
            rows.append({"experiment": experiment, "approach": approach, "source": "?",
                         "receiver": line["receiver"], "path": "?", "number": "",
                         "status": "corrupt", "text": line["text"]})
            continue

        if (source, number) not in sent:
            continue                    # an old packet from an earlier part
        key = (source, number, line["receiver"])
        if key in received_keys:
            continue                    # the same packet twice
        received_keys.add(key)

        info = sent[(source, number)]
        row = {"experiment": experiment, "approach": approach, "source": source,
               "receiver": line["receiver"], "path": path_name(approach, source, line["receiver"]),
               "number": number, "status": "ok",
               "latency_first_ms": ms(line["time_first"] - info["time_send"]),
               "latency_last_ms": ms(line["time_last"] - info["time_send"]),
               "time_send_s": info["time_send"], "time_last_s": line["time_last"]}
        if line["relay_time"] is not None:
            row["relay_ms"] = ms(line["relay_time"] - line["time_last"])
        for field in info:
            if field not in row:
                row[field] = info[field]
        rows.append(row)

    for (source, number) in sent:
        for receiver in expected_receivers(approach, source, names):
            if (source, number, receiver) not in received_keys:
                row = {"experiment": experiment, "approach": approach, "source": source,
                       "receiver": receiver, "path": path_name(approach, source, receiver),
                       "number": number, "status": "lost"}
                info = sent[(source, number)]
                for field in info:
                    if field not in row:
                        row[field] = info[field]
                rows.append(row)
    return rows


def count_status(rows, status):
    count = 0
    for row in rows:
        if row["status"] == status:
            count = count + 1
    return count


# =====================================================================
#   Experiment "paths"
# =====================================================================

def send_series(unit, count, interval, size, extra=None):
    """The unit sends `count` packets, one every `interval` seconds (fixed times).
    `extra` = more fields to save with every packet (for example the packet size)."""
    sent = {}
    start = time.perf_counter() + 0.5
    for number in range(count):
        wait_until(start + number * interval)
        packet = make_packet(unit.role, number, size)
        time_send = time.perf_counter()
        unit.send_data(packet)
        info = {"time_send": time_send}
        if extra is not None:
            info.update(extra)
        sent[(unit.role, number)] = info
        if (number + 1) % 100 == 0:
            print(f"    {number + 1} / {count} sent")      # shows that it is still running
    return sent


def run_paths(units, listeners, count, interval, size, experiment, extra=None):
    """Every unit sends `count` packets, in approach 1 and in approach 2.
    Returns one row per packet per receiver."""
    names = []
    for unit in units:
        names.append(unit.role)

    rows = []
    for approach in config.APPROACHES:
        listeners[0].relay = (approach == 2)      # listeners[0] is the master
        if approach == 1:
            print(f"\n=== {experiment} - approach 1 (no relay) ===")
        else:
            print(f"\n=== {experiment} - approach 2 (master relays) ===")

        for unit in units:
            if approach == 2 and unit.role == "M" and 1 in config.APPROACHES:
                continue                          # the master's own packets: same as approach 1
            print(f"  {unit.name()} sends {count} packets of {size} bytes, one every {interval} s ...")
            sent = send_series(unit, count, interval, size, extra)
            time.sleep(config.LOST_AFTER)
            rows = rows + make_rows(experiment, approach, sent, collect(listeners), names, size)

    listeners[0].relay = False
    return rows


def experiment_paths(units, listeners, options):
    rows = run_paths(units, listeners, options.count, options.interval, options.size, "paths")
    print_paths_summary(rows)
    return rows


def experiment_sizes(units, listeners, options):
    """The paths experiment again, for every packet size in config.SIZES_LIST."""
    rows = []
    for size in config.SIZES_LIST:
        print(f"\n########## packet size {size} bytes ##########")
        rows = rows + run_paths(units, listeners, config.SIZES_COUNT, config.SIZES_INTERVAL,
                                size, "sizes", {"packet_size": size})
    return rows


def print_paths_summary(rows):
    """A short table: every path with ok / lost / median / max."""
    print("\n--- paths summary (delay of the last byte, ms) ---")
    keys = []
    for row in rows:
        key = (row["approach"], row["path"])
        if key not in keys:
            keys.append(key)

    for key in keys:
        path_rows = []
        for row in rows:
            if (row["approach"], row["path"]) == key:
                path_rows.append(row)
        delays = []
        for row in path_rows:
            if row["status"] == "ok":
                delays.append(row["latency_last_ms"])
        delays.sort()
        text = f"  approach {key[0]}  {key[1]:12}  ok {len(delays):4}  lost {count_status(path_rows, 'lost'):4}"
        if len(delays) > 0:
            text = text + f"  median {delays[len(delays) // 2]:7.1f}  max {delays[-1]:7.1f}"
        print(text)


# =====================================================================
#   Experiment "simultaneous"
# =====================================================================

def experiment_simultaneous(units, listeners, options):
    names = []
    for unit in units:
        names.append(unit.role)
    slaves = units[1:]
    if len(slaves) < 2:
        print("\n=== Experiment simultaneous: needs at least 2 slaves - skipped ===")
        return []

    # Every pair of slaves, and all the slaves together.
    groups = []
    for i in range(len(slaves)):
        for j in range(i + 1, len(slaves)):
            groups.append([slaves[i], slaves[j]])
    if len(slaves) > 2:
        groups.append(slaves)

    listeners[0].relay = False
    rows = []
    print("\n=== Experiment simultaneous (no relay) ===")
    for group in groups:
        group_name = ""
        for slave in group:
            group_name = group_name + slave.role + "+"
        group_name = group_name[:-1]
        print(f"  {group_name} send at the same moment, {config.SIMULTANEOUS_COUNT} times ...")

        sent = {}
        start = time.perf_counter() + 0.5
        for number in range(config.SIMULTANEOUS_COUNT):
            wait_until(start + number * config.SIMULTANEOUS_INTERVAL)
            for slave in group:
                time_send = time.perf_counter()
                slave.send_data(make_packet(slave.role, number, options.size))
                sent[(slave.role, number)] = {"time_send": time_send, "group": group_name}
        time.sleep(config.LOST_AFTER)

        new_rows = make_rows("simultaneous", 1, sent, collect(listeners), names, options.size)
        for row in new_rows:
            if row["status"] == "corrupt":
                row["group"] = group_name
        print(f"    at the master: ok {count_status(new_rows, 'ok')}, "
              f"lost {count_status(new_rows, 'lost')}, corrupt {count_status(new_rows, 'corrupt')}")
        rows = rows + new_rows
    return rows


# =====================================================================
#   Experiment "tdma"
# =====================================================================

def load_slot_plan(names):
    """Slot lengths (ms) for every approach: from data/slot_plan.json (made by analyze.py),
    or the same default length for all the slots. The file also holds the typical
    delay of every slot ("typical"), which the guard experiment needs."""
    plan_file = os.path.join(get_data_folder(), config.SLOT_PLAN_FILE)
    if os.path.exists(plan_file):
        file = open(plan_file)
        plan = json.load(file)
        file.close()
        complete = True
        for approach in config.APPROACHES:
            approach = str(approach)
            if approach not in plan:
                complete = False
            else:
                for name in names:
                    if name not in plan[approach]:
                        complete = False
        if complete:
            print(f"  Slot lengths from {plan_file}")
            return plan
        print(f"  {plan_file} does not match this network - using the default slot length")

    print(f"  Slot length {config.TDMA_DEFAULT_SLOT_MS} ms for all slots "
          f"(run analyze.py after the paths experiment to get a measured plan)")
    plan = {}
    for approach in ["1", "2"]:
        plan[approach] = {}
        for name in names:
            plan[approach][name] = config.TDMA_DEFAULT_SLOT_MS
    return plan


def run_tdma(units, listeners, approach, slot_ms, frames, size, experiment, extra=None):
    """Run `frames` TDMA frames: every unit sends at the start of its own slot.
    slot_ms = {"M": 152, "S1": 276, ...}. Returns one row per packet per receiver."""
    names = []
    for unit in units:
        names.append(unit.role)
    listeners[0].relay = (approach == 2)

    # Where every slot starts inside the frame, in seconds.
    slot_offset = {}
    frame_length = 0.0
    layout = ""
    for name in names:
        slot_offset[name] = frame_length
        frame_length = frame_length + slot_ms[name] / 1000
        layout = layout + f"{name}:{slot_ms[name]}ms  "
    print(f"  approach {approach}: frame {ms(frame_length):.0f} ms = {layout}")
    print(f"  running {frames} frames (about {frame_length * frames:.0f} s) ...")

    sent = {}
    start = time.perf_counter() + 1.0
    for frame in range(frames):
        frame_start = start + frame * frame_length
        for unit in units:
            slot_start = frame_start + slot_offset[unit.role]
            wait_until(slot_start)
            time_send = time.perf_counter()
            unit.send_data(make_packet(unit.role, frame, size))
            info = {
                "time_send": time_send,
                "frame": frame,
                "slot_ms": slot_ms[unit.role],
                "frame_ms": ms(frame_length),
                "send_error_ms": ms(time_send - slot_start),
                "frame_start_s": frame_start,
                "slot_start_s": slot_start,
                "slot_end_s": slot_start + slot_ms[unit.role] / 1000,
            }
            if extra is not None:
                info.update(extra)
            sent[(unit.role, frame)] = info
    time.sleep(config.LOST_AFTER)

    rows = make_rows(experiment, approach, sent, collect(listeners), names, size)
    for row in rows:
        if row["status"] == "ok":
            row["offset_in_frame_ms"] = ms(row["time_last_s"] - row["frame_start_s"])
            if row["time_last_s"] > row["slot_end_s"]:
                row["status"] = "late"      # arrived after its slot ended
    print_tdma_summary(rows, names)
    listeners[0].relay = False
    return rows


def experiment_tdma(units, listeners, options):
    names = []
    for unit in units:
        names.append(unit.role)
    print("\n=== Experiment tdma ===")
    plan = load_slot_plan(names)
    rows = []
    for approach in config.APPROACHES:
        rows = rows + run_tdma(units, listeners, approach, plan[str(approach)],
                               options.frames, options.size, "tdma")
    return rows


def experiment_guard(units, listeners, options):
    """TDMA with smaller and bigger guard intervals than planned.
    For every factor in config.GUARD_FACTORS:
        slot = typical delay + factor * planned guard
    factor 0 = no guard at all, factor 1 = the planned guard."""
    names = []
    for unit in units:
        names.append(unit.role)
    print("\n=== Experiment guard ===")
    plan = load_slot_plan(names)
    if "typical" not in plan:
        print("  data/slot_plan.json has no typical delays. Run:  python analyze.py  and try again.")
        return []

    rows = []
    for factor in config.GUARD_FACTORS:
        print(f"\n----- guard factor {factor} (x the planned guard interval) -----")
        for approach in config.APPROACHES:
            key = str(approach)
            slot_ms = {}
            for name in names:
                typical = plan["typical"][key][name]
                guard = plan[key][name] - typical
                slot_ms[name] = round(typical + factor * guard)
            rows = rows + run_tdma(units, listeners, approach, slot_ms, config.GUARD_FRAMES,
                                   options.size, "guard", {"guard_factor": factor})
    return rows


def print_tdma_summary(rows, names):
    """For every slot: how many packets arrived in the slot, late, or lost.
    The echo (a slave hearing its own packet back) is not counted."""
    for name in names:
        slot_rows = []
        for row in rows:
            if row["source"] == name and row["receiver"] != name:
                slot_rows.append(row)
        print(f"    slot {name:3}: in slot {count_status(slot_rows, 'ok'):5}  "
              f"late {count_status(slot_rows, 'late'):5}  lost {count_status(slot_rows, 'lost'):5}")


# =====================================================================
#   Experiment "startup": start-up and stabilization with simulated clocks
# =====================================================================

class SimClock:
    """The clock of one unit. Its time = offset + rate * (true time).
    The true time is the PC clock, so the real error of every clock is always known."""

    def __init__(self, offset, drift_ppm):
        self.offset = offset                      # seconds
        self.rate = 1 + drift_ppm * 1e-6
        self.drift_ppm = drift_ppm

    def local(self, true_time):
        return self.offset + self.rate * true_time

    def true(self, local_time):
        return (local_time - self.offset) / self.rate


def wrap(value, period):
    """Bring a time difference to -period/2 ... +period/2 (one frame later = the same slot)."""
    return (value + period / 2) % period - period / 2


def experiment_startup(units, listeners, options, run_info):
    """Every unit starts with a random clock and sends in its slot by its own clock.
    Repeated for every mode in config.STARTUP_MODES. Approach 2 (the master relays)."""
    names = []
    for unit in units:
        names.append(unit.role)
    print("\n=== Experiment startup (approach 2) ===")
    plan = load_slot_plan(names)
    if "2" not in plan or "delays" not in plan:
        print("  data/slot_plan.json has no approach 2 plan or no path delays. "
              "Run the paths experiment and analyze.py first.")
        return []
    slot_ms = plan["2"]

    # Where every slot starts inside the frame (seconds), and the frame length.
    slot_offset = {}
    frame_length = 0.0
    for name in names:
        slot_offset[name] = frame_length
        frame_length = frame_length + slot_ms[name] / 1000
    print(f"  frame {ms(frame_length):.0f} ms, {config.STARTUP_FRAMES} frames per mode, "
          f"modes {config.STARTUP_MODES}")

    rows = []
    sync_rows = []
    for mode in config.STARTUP_MODES:
        mode_rows, mode_sync = run_startup(units, listeners, mode, slot_ms, slot_offset,
                                           frame_length, plan["delays"], options.size)
        rows = rows + mode_rows
        sync_rows = sync_rows + mode_sync
    listeners[0].relay = False

    if len(sync_rows) > 0:
        save_rows(sync_rows, "sync", run_info)    # the clock errors, frame by frame
    return rows


def run_startup(units, listeners, mode, slot_ms, slot_offset, frame_length, delays, size):
    names = []
    for unit in units:
        names.append(unit.role)
    unit_of = {}
    for unit in units:
        unit_of[unit.role] = unit

    # Same random start for every mode (same seed), so the modes can be compared.
    chance = random.Random(config.STARTUP_SEED)
    clocks = {}
    for name in names:
        offset = chance.uniform(-config.STARTUP_OFFSET, config.STARTUP_OFFSET) * frame_length
        drift = chance.uniform(-config.STARTUP_DRIFT_PPM, config.STARTUP_DRIFT_PPM)
        clocks[name] = SimClock(offset, drift)
    print(f"\n  ----- mode '{mode}' -----")
    for name in names:
        print(f"    {name}: start offset {ms(clocks[name].offset):8.1f} ms, "
              f"drift {clocks[name].drift_ppm:7.1f} ppm")

    listeners[0].relay = True
    collect(listeners)                               # forget anything old
    start = time.perf_counter() + 1.0                # true time 0 of this run
    master = clocks["M"]

    # The first frame of every unit that is still ahead (a unit whose clock is ahead
    # skips the frames that already "passed" by its clock).
    next_frame = {}
    for name in names:
        frame = 0
        while clocks[name].true(frame * frame_length + slot_offset[name]) < 0:
            frame = frame + 1
        next_frame[name] = frame

    sent = {}            # (source, frame) -> info
    sync_rows = []
    rows = []

    def handle_lines():
        """Read what arrived: correct the clocks (mode "master") and keep rows."""
        for line in collect(listeners):
            source, number = read_packet(line["text"], size)
            arrival = line["time_last"] - start
            if source is None:
                rows.append({"experiment": "startup", "mode": mode, "approach": 2,
                             "source": "?", "receiver": line["receiver"], "path": "?",
                             "status": "corrupt", "arrival_s": arrival,
                             "time_last_s": line["time_last"], "text": line["text"]})
                continue
            if (source, number) not in sent:
                continue
            info = sent[(source, number)]
            rows.append({"experiment": "startup", "mode": mode, "approach": 2,
                         "source": source, "receiver": line["receiver"],
                         "path": path_name(2, source, line["receiver"]), "number": number,
                         "status": "received", "send_s": info["send_s"], "arrival_s": arrival,
                         "time_send_s": info["time_send"], "time_last_s": line["time_last"],
                         "latency_last_ms": ms(line["time_last"] - info["time_send"])})

            # Mode "master": a slave corrects its clock by the master's packet.
            if mode == "master" and source == "M" and line["receiver"] != "M":
                receiver = line["receiver"]
                expected = number * frame_length + slot_offset["M"] + delays[f"M->{receiver}"] / 1000
                error = wrap(clocks[receiver].local(arrival) - expected, frame_length)
                clocks[receiver].offset = clocks[receiver].offset - config.STARTUP_GAIN * error

    # Send until every unit sent STARTUP_FRAMES frames: always the unit whose next
    # transmission (by its own clock) comes first.
    while True:
        best = None
        best_time = None
        for name in names:
            if next_frame[name] >= config.STARTUP_FRAMES:
                continue
            local_time = next_frame[name] * frame_length + slot_offset[name]
            true_time = clocks[name].true(local_time)
            if best is None or true_time < best_time:
                best = name
                best_time = true_time
        if best is None:
            break

        # Wait, and meanwhile read what arrives (the clock corrections happen here).
        while best_time + start - time.perf_counter() > 0.004:
            handle_lines()
            time.sleep(0.001)
        wait_until(best_time + start)

        frame = next_frame[best]
        time_send = time.perf_counter()
        unit_of[best].send_data(make_packet(best, frame, size))
        sent[(best, frame)] = {"time_send": time_send, "send_s": time_send - start}
        next_frame[best] = frame + 1

        # The true clock errors, once per master frame (the master is the reference).
        if best == "M":
            now = time_send - start
            for name in names:
                error = wrap(clocks[name].local(now) - master.local(now), frame_length)
                sync_rows.append({"experiment": "sync", "mode": mode, "frame": frame,
                                  "node": name, "time_s": round(now, 4),
                                  "clock_error_ms": ms(error)})

    time.sleep(config.LOST_AFTER)
    handle_lines()

    # Judge every packet by the master's frames (the reference): did it arrive
    # inside its slot, as it would in a synchronized network?
    for row in rows:
        if row["status"] == "corrupt":
            reference = math.floor(master.local(row["arrival_s"]) / frame_length)
            row["frame"] = reference
            row["frame_start_s"] = start + master.true(reference * frame_length)
            continue
        # The master frame whose slot for this source is nearest to the send time.
        master_time = master.local(row["send_s"])
        reference = round((master_time - slot_offset[row["source"]]) / frame_length)
        slot_start = master.true(reference * frame_length + slot_offset[row["source"]])
        slot_end = slot_start + slot_ms[row["source"]] / 1000
        row["frame"] = reference
        row["frame_start_s"] = start + master.true(reference * frame_length)
        row["slot_start_s"] = start + slot_start
        row["slot_end_s"] = start + slot_end
        row["slot_ms"] = slot_ms[row["source"]]
        row["offset_in_frame_ms"] = ms(row["arrival_s"] - master.true(reference * frame_length))
        # In slot = arrived after its slot started and before it ended (like the tdma test).
        if slot_start <= row["arrival_s"] <= slot_end:
            row["status"] = "in_slot"
        else:
            row["status"] = "out_of_slot"

    # A short summary: the first and the last frames.
    errors_end = []
    for line in sync_rows:
        if line["frame"] >= config.STARTUP_FRAMES - 5 and line["node"] != "M":
            errors_end.append(abs(line["clock_error_ms"]))
    in_slot = 0
    for row in rows:
        if row["status"] == "in_slot":
            in_slot = in_slot + 1
    corrupt = 0
    for row in rows:
        if row["status"] == "corrupt":
            corrupt = corrupt + 1
    text = f"    received {len(rows)} lines: in slot {in_slot}, corrupt {corrupt}"
    if len(errors_end) > 0:
        text = text + f" | biggest clock error in the last 5 frames: {max(errors_end):.1f} ms"
    print(text)
    return rows, sync_rows


# =====================================================================
#   Saving
# =====================================================================

def get_data_folder():
    """The folder 'data' next to this file (created if it does not exist)."""
    code_folder = os.path.dirname(os.path.abspath(__file__))
    folder = os.path.join(code_folder, config.DATA_FOLDER)
    os.makedirs(folder, exist_ok=True)
    return folder


def save_rows(rows, experiment, run_info):
    """Save the rows to data/<experiment>_<run_id>.csv. run_info is added to every row."""
    columns = list(run_info.keys())
    for row in rows:
        for field in row:
            if field not in columns:
                columns.append(field)

    file_path = os.path.join(get_data_folder(), f"{experiment}_{run_info['run_id']}.csv")
    file = open(file_path, "w", newline="")
    writer = csv.DictWriter(file, fieldnames=columns, restval="")
    writer.writeheader()
    for row in rows:
        full_row = dict(run_info)
        full_row.update(row)
        writer.writerow(full_row)
    file.close()
    print(f"  saved: {file_path}")


# =====================================================================
#   Main
# =====================================================================

def main():
    # Let the background listeners take the clock quickly while the main thread waits.
    sys.setswitchinterval(0.0005)

    # ---------- Step 1: settings ----------
    options = read_command_line()
    options.experiment = options.experiment.lower()
    if options.experiment == "all":
        experiments = ["paths", "simultaneous", "tdma"]
    elif options.experiment in ["paths", "simultaneous", "tdma", "sizes", "guard", "startup"]:
        experiments = [options.experiment]
    else:
        print("--experiment must be all, paths, simultaneous, tdma, sizes, guard or startup")
        return
    if options.size < 12:
        print("--size must be at least 12")
        return

    # ---------- Step 2: open the units ----------
    units = open_units(options.baud, options.units)
    if units is None:
        return
    master = units[0]
    slaves = units[1:]

    if options.restore:
        close_star(master, slaves)
        for unit in units:
            unit.close()
        return

    run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    ports_text = ""
    for unit in units:
        ports_text = ports_text + f"{unit.role}={unit.port} "
    run_info = {"run_id": run_id, "units": len(units), "baud": options.baud,
                "packet_size": options.size, "ports": ports_text.strip()}

    # ---------- Step 3: build the star, run, and always close at the end ----------
    listeners = []
    try:
        if not build_star(master, slaves, config.CONNECT_TIMEOUT):
            print("\n[X] The star network did not work - no experiment was run.")
            return

        for unit in units:
            listener = Listener(unit, unit.role)
            listener.start()
            listeners.append(listener)
        time.sleep(0.5)
        collect(listeners)                     # forget anything old

        for experiment in experiments:
            if experiment == "paths":
                rows = experiment_paths(units, listeners, options)
            elif experiment == "simultaneous":
                rows = experiment_simultaneous(units, listeners, options)
            elif experiment == "sizes":
                rows = experiment_sizes(units, listeners, options)
            elif experiment == "guard":
                rows = experiment_guard(units, listeners, options)
            elif experiment == "startup":
                rows = experiment_startup(units, listeners, options, run_info)
            else:
                rows = experiment_tdma(units, listeners, options)
            if len(rows) > 0:
                save_rows(rows, experiment, run_info)
    finally:
        # Runs also on an error or Ctrl+C, so the Paranis are left in a known state.
        # (Press Ctrl+C only ONCE and wait: a second Ctrl+C stops this cleanup too.)
        print("\nClosing - please wait, do not press Ctrl+C again ...")
        for listener in listeners:
            listener.stop()
        close_star(master, slaves)
        for unit in units:
            unit.close()

    print("\nDone. Now run:  python analyze.py")


# Run main() only when this file is run directly (python characterization.py).
if __name__ == "__main__":
    main()
