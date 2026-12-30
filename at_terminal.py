"""
at_terminal.py  -  type AT commands to ONE Parani and see its answers.

How to run:
    python at_terminal.py COM9      talk to the Parani on COM9
    python at_terminal.py           use the first Parani that is found

While it runs:
    type an AT command and press Enter   (for example: AT, AT+BTINFO?, AT+MLIST?)
    press Enter on an empty line         show messages that arrived by themselves (CONNECT ...)
    type quit                            exit

Commands: manual, Appendix B (p.39-50) and chapter 4 (p.31-34).
"""
import sys

import config
from parani import Parani
from port_finder import find_paranis


def choose_port():
    """The port from the command line, or the first Parani that answers."""
    if len(sys.argv) > 1:
        return sys.argv[1].upper()

    print("Looking for a Parani on all COM ports ...")
    found_ports = find_paranis(config.BAUD_RATE, config.PARITY, config.STOP_BITS)
    print()
    if len(found_ports) == 0:
        return None
    return found_ports[0]


def main():
    port = choose_port()
    if port is None:
        print("No Parani found.")
        return

    try:
        unit = Parani(port, config.BAUD_RATE, config.PARITY, config.STOP_BITS)
    except Exception as error:
        print(f"Could not open {port}: {error}")
        return

    print(f"Connected to {port} ({config.BAUD_RATE} baud). Type AT commands, 'quit' to exit.\n")

    while True:
        command = input("> ").strip()

        if command.lower() == "quit":
            break

        if command == "":
            # Show whatever arrived without asking (for example CONNECT / DISCONNECT).
            data = unit.ser.read(unit.ser.in_waiting)
            text = data.decode(errors="replace").strip()
            if text == "":
                print("  (nothing new)")
            else:
                print("  " + text)
            continue

        lines, answer, seconds = unit.send_command(command, timeout=5)
        for line in lines:
            print("  " + line)
        if answer is None:
            print(f"  (no OK / ERROR within 5 s)   [{seconds * 1000:.0f} ms]")
        else:
            print(f"  {answer}   [{seconds * 1000:.0f} ms]")

    unit.close()


# Run main() only when this file is run directly (python at_terminal.py).
if __name__ == "__main__":
    main()
