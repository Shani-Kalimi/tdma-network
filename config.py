"""
config.py
All the settings of the project in one place.
To change a default, change the value here.

Manual = Sena Parani-SD1000 User Guide v2.0.9.2
"""

# ---------------- COM ports ----------------
# None = find the Paranis automatically (send AT to every COM port).
# To always use a fixed port, write it here, for example:  MASTER_PORT = "COM8"
MASTER_PORT = None
SLAVE_PORT = None


# ---------------- Serial line (PC <-> Parani) ----------------
# Must match the settings of the Parani. Factory default: 9600 8N1 (manual 3.3, p.15)
BAUD_RATE = 9600
DATA_BITS = 8        # the Parani supports only 8 data bits (manual 3.4)
PARITY = "N"         # "N" = none, "E" = even, "O" = odd
STOP_BITS = 1        # 1 or 2

READ_TIMEOUT = 0.05  # seconds that one read waits for data
WRITE_TIMEOUT = 2    # seconds that one write waits before giving up


# ---------------- AT commands and Bluetooth link ----------------
COMMAND_TIMEOUT = 2.0    # seconds to wait for OK / ERROR after a command
CONNECT_TIMEOUT = 30.0   # seconds to wait for CONNECT
TEST_MESSAGE = "PING"    # sent in both directions to check that data really passes


# ---------------- Star network (characterization.py) ----------------
# Multi-Drop star (manual chapter 4): one master + 1 to 4 slaves.
# Names used everywhere: "M" = master, "S1", "S2", ... = slaves.
STAR_MASTER_PORT = "COM5"    # COM port of the master. None = the first Parani that is found
STAR_UNITS = None          # how many Paranis to use (2 to 5). None = all that are found

PACKET_SIZE = 16           # bytes in one packet, including the end of line (at least 12)

# Which approaches every experiment runs:  1 = no relay,  2 = the master relays.
# Approach 2 was chosen (see the characterization report). [1, 2] = compare both.
APPROACHES = [2]
LOST_AFTER = 2.0           # seconds: a packet that did not arrive by then is "lost"

# ---------------- Experiment "paths" ----------------
PATHS_COUNT = 300          # packets sent by every transmitter, in every approach
PATHS_INTERVAL = 0.3       # seconds between two packets (longer than the slowest path)

# ---------------- Experiment "simultaneous" ----------------
SIMULTANEOUS_COUNT = 100   # how many times each group of slaves sends at the same moment
SIMULTANEOUS_INTERVAL = 0.5

# ---------------- Experiment "tdma" ----------------
TDMA_FRAMES = 200          # how many TDMA frames to run in every approach
TDMA_DEFAULT_SLOT_MS = 300 # slot length when there is no slot plan from analyze.py
SLOT_PLAN_FILE = "slot_plan.json"   # written by analyze.py into DATA_FOLDER

# ---------------- Experiment "sizes" ----------------
SIZES_LIST = [12, 16, 32, 64]   # packet sizes to compare, in bytes (at least 12)
SIZES_COUNT = 100               # packets from every transmitter, for every size
SIZES_INTERVAL = 0.5            # seconds between packets (big packets take longer)

# ---------------- Experiment "guard" ----------------
GUARD_FACTORS = [0, 0.25, 0.5, 0.75, 1.0]   # part of the planned guard interval to use
GUARD_FRAMES = 100                          # frames for every factor, in every approach

# ---------------- Experiment "startup" (start-up and stabilization) ----------------
# Every unit gets its own simulated clock: a random offset and a small drift.
# Every unit sends in its slot by ITS OWN clock. The run is repeated for every mode:
#   "none"   - no correction: the clocks stay apart (shows why sync is needed)
#   "master" - every slave corrects its clock by the master's packets
STARTUP_MODES = ["none", "master"]
STARTUP_FRAMES = 60          # frames in every mode
STARTUP_OFFSET = 0.5         # start offset: random, up to +-this part of a frame
STARTUP_DRIFT_PPM = 500      # clock drift: random, up to +-this many ppm (exaggerated on purpose)
STARTUP_GAIN = 0.5           # part of the measured error that a slave corrects at once
STARTUP_SEED = 1             # same seed = same start offsets and drifts in every mode

# ---------------- analyze.py ----------------
PLAN_PERCENTILE = 99.9     # a slot must be long enough for this % of the packets
PLAN_MARGIN_MS = 5         # extra safety margin added to every slot

DATA_FOLDER = "data"       # folder (next to the code) where all results are saved


# ---------------- Allowed values (manual 3.3, p.15) ----------------
ALLOWED_BAUD_RATES = [1200, 2400, 4800, 9600, 14400, 19200, 38400,
                      57600, 115200, 230400, 460800, 921600]
ALLOWED_PARITY = ["N", "E", "O"]
ALLOWED_STOP_BITS = [1, 2]


def check_serial_settings(baud_rate, parity, stop_bits):
    """Return an error message if a setting is not allowed, or None if all is fine."""
    if baud_rate not in ALLOWED_BAUD_RATES:
        return f"Baud rate {baud_rate} is not supported. Allowed: {ALLOWED_BAUD_RATES}"
    if parity not in ALLOWED_PARITY:
        return f"Parity {parity} is not supported. Allowed: {ALLOWED_PARITY}"
    if stop_bits not in ALLOWED_STOP_BITS:
        return f"Stop bits {stop_bits} is not supported. Allowed: {ALLOWED_STOP_BITS}"
    return None
