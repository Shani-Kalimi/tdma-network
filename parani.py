"""
parani.py
The class Parani: everything we can do with ONE Parani-SD1000 on ONE COM port.

The Parani has two modes (manual, Appendix B):
  - Command mode: we send AT commands, it answers OK / ERROR / CONNECT / DISCONNECT.
  - Data mode (after CONNECT): every byte we write goes over Bluetooth
    to the other Parani. Sending "+++" brings it back to command mode.
"""
import threading
import time

import serial

import config


class Parani:

    def __init__(self, port, baud_rate, parity, stop_bits, role=""):
        self.port = port      # for example "COM8"
        self.role = role      # for example "M" or "S1" - only used when printing
        self.write_lock = threading.Lock()   # two threads must not write at the same moment
        self.ser = serial.Serial(
            port=port,
            baudrate=baud_rate,
            bytesize=config.DATA_BITS,
            parity=parity,
            stopbits=stop_bits,
            timeout=config.READ_TIMEOUT,
            write_timeout=config.WRITE_TIMEOUT,
        )

    def name(self):
        """Text for printing, for example 'COM8 (master)'."""
        if self.role == "":
            return self.port
        return f"{self.port} ({self.role})"

    def close(self):
        self.ser.close()

    # =================== Reading ===================

    def read_line(self, timeout):
        """Read one line (without the CR/LF at its end).
        Return None if no full line arrived within `timeout` seconds."""
        line = b""
        end_time = time.time() + timeout
        while time.time() < end_time:
            byte = self.ser.read(1)
            if byte == b"":
                continue                  # nothing yet, keep waiting
            if byte == b"\n":
                return line.decode(errors="replace").strip()
            line = line + byte
        return None

    def wait_for(self, start_text, timeout):
        """Wait for a line that starts with `start_text` (for example "CONNECT").
        Return that line, or None if it did not arrive or ERROR arrived."""
        end_time = time.time() + timeout
        while time.time() < end_time:
            line = self.read_line(end_time - time.time())
            if line is None or line == "ERROR":
                return None
            if line.startswith(start_text):
                return line
        return None

    # =================== AT commands (command mode) ===================

    def send_command(self, command, timeout=config.COMMAND_TIMEOUT):
        """Send one AT command and wait for OK or ERROR.

        Returns three things:
          lines   - the data lines that came before OK / ERROR
          answer  - "OK", "ERROR", or None if nothing came back in time
          seconds - how long it took, from sending to the answer
        """
        self.ser.reset_input_buffer()          # forget old data
        start = time.perf_counter()
        self.ser.write((command + "\r").encode())   # every command ends with CR

        lines = []
        answer = None
        end_time = time.time() + timeout
        while time.time() < end_time:
            line = self.read_line(end_time - time.time())
            if line is None:
                break                          # time is up
            if line == "" or line == command:
                continue                       # skip empty lines and an echo of the command
            if line == "OK" or line == "ERROR":
                answer = line
                break
            lines.append(line)

        seconds = time.perf_counter() - start
        return lines, answer, seconds

    def is_alive(self, timeout=config.COMMAND_TIMEOUT):
        """Send AT. True if the Parani answered OK."""
        lines, answer, seconds = self.send_command("AT", timeout)
        return answer == "OK"

    def get_info(self):
        """AT+BTINFO? (manual B.3.6).
        Returns a dictionary with the Bluetooth settings, or None."""
        lines, answer, seconds = self.send_command("AT+BTINFO?")
        for line in lines:
            parts = line.split(",")
            if len(parts) == 7:
                info = {
                    "address": parts[0],
                    "name": parts[1],
                    "mode": parts[2],
                    "status": parts[3],
                    "auth": parts[4],
                    "encrypt": parts[5],
                    "flow": parts[6],
                }
                return info
        return None

    def get_address(self):
        """The Bluetooth address of this Parani (12 hex digits), or None."""
        info = self.get_info()
        if info is None:
            return None
        return info["address"]

    def escape(self):
        """'+++' (manual B.3.13): leave data mode and go back to command mode."""
        time.sleep(1.0)                 # be quiet a moment before the escape
        self.ser.write(b"+++")
        time.sleep(1.0)
        self.ser.reset_input_buffer()

    def make_ready(self, timeout=config.COMMAND_TIMEOUT):
        """Bring the Parani to a state where it accepts AT commands.
        Return True if it is ready."""
        if not self.is_alive(timeout):
            # Maybe it is still connected from an earlier run (data mode).
            self.escape()
            self.send_command("ATH", timeout)
            if not self.is_alive(timeout):
                return False
        self.send_command("AT+BTCANCEL", timeout)   # stop a scan or dial that is still running
        return self.is_alive(timeout)

    def wait_until_alive(self, seconds):
        """Keep sending AT until the Parani answers OK (for example after a reboot).
        Return True if it answered within `seconds`."""
        end_time = time.time() + seconds
        while time.time() < end_time:
            if self.is_alive(timeout=0.5):
                return True
        return False

    def set_multi_mode(self, mode_number):
        """AT+MULTI,n (manual 4.3.1):
             0 = Single connection (default), 1 = Multi-Drop, 2 = Node Switching.
        The Parani reboots after this command.
        Return True if it answers again after the reboot."""
        self.send_command(f"AT+MULTI,{mode_number}", timeout=3)
        time.sleep(2)                       # give it time to reboot
        return self.wait_until_alive(15)

    def get_multi_list(self):
        """AT+MLIST? (manual 4.3.2): current mode and connected slaves, as a list of lines."""
        lines, answer, seconds = self.send_command("AT+MLIST?")
        return lines

    # =================== Bluetooth connection ===================

    def wait_for_connection(self, seconds):
        """Slave side: AT+BTSCAN,3,seconds (manual B.3.18).
        The Parani answers OK now; CONNECT comes later (use wait_for)."""
        lines, answer, time_taken = self.send_command(f"AT+BTSCAN,3,{int(seconds)}")
        return answer == "OK"

    def dial(self, address):
        """Master side: ATD<address> (manual B.3.21).
        The Parani answers OK now; CONNECT comes later (use wait_for)."""
        lines, answer, time_taken = self.send_command(f"ATD{address}")
        return answer == "OK"

    def cancel(self):
        """AT+BTCANCEL: stop waiting / dialing."""
        self.send_command("AT+BTCANCEL")

    def disconnect(self):
        """Leave data mode, then ATH (manual B.3.22) to close the Bluetooth link."""
        self.escape()
        self.send_command("ATH", timeout=5)

    # =================== Data (data mode) ===================

    def send_data(self, text):
        """Send text to the other Parani (only works after CONNECT)."""
        self.write_lock.acquire()
        self.ser.write(text.encode())
        self.write_lock.release()

    def receive_data(self, timeout=1.0, quiet_time=0.2):
        """Collect what arrives from the other Parani.
        Stop when nothing new came for `quiet_time` seconds,
        or after `timeout` seconds in total. Returns text."""
        data = b""
        end_time = time.time() + timeout
        last_byte_time = time.time()
        while time.time() < end_time:
            waiting = self.ser.in_waiting
            if waiting == 0:
                waiting = 1
            chunk = self.ser.read(waiting)
            if chunk != b"":
                data = data + chunk
                last_byte_time = time.time()
            elif data != b"" and time.time() - last_byte_time > quiet_time:
                break
        return data.decode(errors="replace")
