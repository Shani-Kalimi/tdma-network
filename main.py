"""
main.py  -  THE FILE YOU RUN.
Connects two Parani-SD1000 units over Bluetooth and checks that data passes.

How to run:
    python main.py                                find both Paranis automatically
    python main.py --list                         only show which COM ports have a Parani
    python main.py --master COM8 --slave COM10    use fixed COM ports
    python main.py --baud 115200 --timeout 60     change settings for this run only
    python main.py --help                         show all options

All the defaults are in config.py.
Needs pyserial (pip install pyserial).

Files of the project:
    main.py         - this file: runs the steps one after the other
    config.py       - all the settings
    parani.py       - the class Parani: talking to one Parani
    port_finder.py  - finds on which COM ports there is a Parani
    link.py         - connects two Paranis and checks the link
"""
import argparse

import config
from link import connect_two_units, disconnect_two_units
from parani import Parani
from port_finder import find_paranis


def read_command_line():
    """Read the options from the command line.
    Every option that is not given takes its default from config.py."""
    parser = argparse.ArgumentParser(description="Connect two Parani-SD1000 units.")
    parser.add_argument("--master", default=config.MASTER_PORT, help="COM port of the master")
    parser.add_argument("--slave", default=config.SLAVE_PORT, help="COM port of the slave")
    parser.add_argument("--baud", type=int, default=config.BAUD_RATE, help="baud rate")
    parser.add_argument("--parity", default=config.PARITY, help="N, E or O")
    parser.add_argument("--stopbits", type=int, default=config.STOP_BITS, help="1 or 2")
    parser.add_argument("--timeout", type=float, default=config.CONNECT_TIMEOUT,
                        help="seconds to wait for CONNECT")
    parser.add_argument("--list", action="store_true",
                        help="only show the COM ports where a Parani answers")
    parser.add_argument("--stay-connected", action="store_true",
                        help="do not disconnect at the end")
    return parser.parse_args()


def choose_ports(master_port, slave_port, found_ports):
    """Fill in the master / slave port that was not chosen, from the ports that answered."""
    free_ports = []
    for port in found_ports:
        if port != master_port and port != slave_port:
            free_ports.append(port)

    if master_port is None and len(free_ports) > 0:
        master_port = free_ports.pop(0)
    if slave_port is None and len(free_ports) > 0:
        slave_port = free_ports.pop(0)

    return master_port, slave_port


def main():
    # ---------- Step 1: settings ----------
    options = read_command_line()
    baud_rate = options.baud
    parity = options.parity.upper()
    stop_bits = options.stopbits

    error = config.check_serial_settings(baud_rate, parity, stop_bits)
    if error is not None:
        print(error)
        return

    master_port = options.master
    slave_port = options.slave
    if master_port is not None:
        master_port = master_port.upper()
    if slave_port is not None:
        slave_port = slave_port.upper()

    # ---------- Step 2: find the COM ports ----------
    if options.list or master_port is None or slave_port is None:
        print("Looking for Paranis on all COM ports ...")
        found_ports = find_paranis(baud_rate, parity, stop_bits)
        if len(found_ports) == 0:
            print("Paranis found on: none\n")
        else:
            print(f"Paranis found on: {', '.join(found_ports)}\n")

        if options.list:
            return

        master_port, slave_port = choose_ports(master_port, slave_port, found_ports)

    if master_port is None or slave_port is None:
        print("Need two Paranis that answer AT. Check that both are powered "
              "(Mode LED green) and plugged into the hub.")
        return
    if master_port == slave_port:
        print("Master and slave must be on different COM ports.")
        return

    print(f"Serial: {baud_rate} {config.DATA_BITS}{parity}{stop_bits} | "
          f"master {master_port} | slave {slave_port}\n")

    # ---------- Step 3: open the two ports ----------
    try:
        master = Parani(master_port, baud_rate, parity, stop_bits, role="master")
    except Exception as error:
        print(f"Could not open {master_port}: {error}")
        return
    try:
        slave = Parani(slave_port, baud_rate, parity, stop_bits, role="slave")
    except Exception as error:
        print(f"Could not open {slave_port}: {error}")
        master.close()
        return

    # ---------- Step 4: connect over Bluetooth ----------
    connected = connect_two_units(master, slave, options.timeout)

    # ---------- Step 5: print the result ----------
    print()
    if connected:
        print(f"Good connection: {master_port} (master) <-> {slave_port} (slave)")
    else:
        print(f"No connection between {master_port} and {slave_port}")

    # ---------- Step 6: disconnect and close ----------
    if connected and not options.stay_connected:
        disconnect_two_units(master, slave)
        print("Disconnected (both units back in command mode).")

    master.close()
    slave.close()


# Run main() only when this file is run directly (python main.py).
if __name__ == "__main__":
    main()
