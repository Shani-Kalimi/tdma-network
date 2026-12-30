"""
listener.py
A Listener reads one COM port all the time, in the background, and writes down
every line that arrives, with the exact time it arrived.

Relay mode (used only on the master, in approach 2):
every packet that arrives from a slave is sent straight back out by the master,
so the master's Parani broadcasts it to all the slaves.
"""
import threading
import time


class Listener:

    def __init__(self, unit, node_name):
        self.unit = unit              # the Parani object
        self.node_name = node_name    # "M", "S1", ...
        self.relay = False            # True = send every slave packet back out (master only)
        self.lines = []               # every line received: a dictionary per line
        self.lock = threading.Lock()  # protects self.lines (two threads use it)
        self.running = False
        self.thread = None

    def start(self):
        self.running = True
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()

    def stop(self):
        self.running = False
        self.thread.join()

    def take_lines(self):
        """Return all the lines received so far, and start a new empty list."""
        self.lock.acquire()
        lines = self.lines
        self.lines = []
        self.lock.release()
        return lines

    def loop(self):
        """Runs in the background until stop() is called."""
        buffer = b""
        line_start_time = None
        while self.running:
            first_byte = self.unit.ser.read(1)       # waits up to READ_TIMEOUT for a byte
            if first_byte == b"":
                continue
            arrival_time = time.perf_counter()
            data = first_byte + self.unit.ser.read(self.unit.ser.in_waiting)

            for i in range(len(data)):
                byte = data[i:i + 1]
                if buffer == b"":
                    line_start_time = arrival_time   # first byte of a new line
                buffer = buffer + byte
                if byte == b"\n":
                    self.handle_line(buffer, line_start_time, arrival_time)
                    buffer = b""

    def handle_line(self, raw_line, time_first_byte, time_last_byte):
        text = raw_line.decode(errors="replace").strip()

        relay_time = None
        if self.relay and text != "" and not text.startswith("M,"):
            self.unit.send_data(text + "\n")         # the master passes it on to all slaves
            relay_time = time.perf_counter()

        line = {
            "receiver": self.node_name,
            "text": text,
            "time_first": time_first_byte,
            "time_last": time_last_byte,
            "relay_time": relay_time,
        }
        self.lock.acquire()
        self.lines.append(line)
        self.lock.release()
