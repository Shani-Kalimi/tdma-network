"""
port_finder.py
Finds on which COM ports a Parani is connected,
by sending AT to every COM port and checking who answers OK.
"""
import serial
from serial.tools import list_ports

from parani import Parani


def port_number(port):
    """'COM10' -> 10. Used to sort the ports: COM3, COM5, COM10 (not COM10, COM3)."""
    digits = ""
    for char in port.device:
        if char.isdigit():
            digits = digits + char
    if digits == "":
        return 0
    return int(digits)


def list_com_ports():
    """All the COM ports that Windows knows, sorted by number."""
    ports = list_ports.comports()
    ports.sort(key=port_number)
    return ports


def find_paranis(baud_rate, parity, stop_bits):
    """Return a list of the COM ports where a Parani answered, for example ["COM8", "COM10"].

    Windows' own Bluetooth COM ports ("Standard Serial over Bluetooth link")
    are skipped: opening them makes Windows try a wireless connection,
    which can hang for a long time.
    """
    found = []

    for port in list_com_ports():
        description = port.description

        if "bluetooth" in description.lower():
            print(f"  {port.device}: skipped   [{description}]")
            continue

        print(f"  {port.device}: checking ...   [{description}]")

        # Try to open the port.
        try:
            unit = Parani(port.device, baud_rate, parity, stop_bits)
        except Exception as error:
            print(f"  {port.device}: cannot open ({error})")
            continue

        # Ask: is there a Parani here?
        try:
            answered = unit.make_ready(timeout=0.5)
        except serial.SerialTimeoutException:
            answered = False
            print(f"  {port.device}: write timed out")
        unit.close()

        if answered:
            print(f"  {port.device}: Parani found")
            found.append(port.device)
        else:
            print(f"  {port.device}: no answer")

    return found
