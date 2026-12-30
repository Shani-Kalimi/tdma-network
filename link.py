"""
link.py
Build a Bluetooth link between two Paranis, check that data passes, and close it.
"""
import config


def connect_two_units(master, slave, connect_timeout):
    """Connect master -> slave over Bluetooth.
    Return True if the link works and data passes in both directions."""

    # Step 1: both units answer AT.
    for unit in [master, slave]:
        if not unit.make_ready():
            print(f"[X] {unit.name()}: no answer to AT. "
                  f"Check power (Mode LED green), COM number and baud rate.")
            return False
        print(f"[1] {unit.name()}: AT -> OK")

    # Step 2: read the Bluetooth address of the slave.
    address = slave.get_address()
    if address is None:
        print(f"[X] {slave.name()}: could not read the Bluetooth address (AT+BTINFO?)")
        return False
    print(f"[2] {slave.name()}: Bluetooth address {address}")

    # Step 3: the slave waits for a connection, the master dials it.
    if not slave.wait_for_connection(connect_timeout):
        print(f"[X] {slave.name()}: AT+BTSCAN failed")
        return False
    if not master.dial(address):
        print(f"[X] {master.name()}: ATD{address} failed")
        slave.cancel()
        return False
    print(f"[3] {master.name()} dialing {address} (up to {connect_timeout:.0f} s) ...")

    # Step 4: both sides should say CONNECT.
    master_line = master.wait_for("CONNECT", connect_timeout)
    slave_line = slave.wait_for("CONNECT", 5)
    if master_line is None or slave_line is None:
        print(f"[X] No CONNECT (master: {master_line}, slave: {slave_line})")
        master.cancel()
        slave.cancel()
        return False
    print(f"[4] {master.name()}: {master_line} | {slave.name()}: {slave_line}")

    # Step 5: data really passes, in both directions.
    if not check_data_one_way(master, slave):
        return False
    if not check_data_one_way(slave, master):
        return False
    return True


def check_data_one_way(sender, receiver):
    """Send TEST_MESSAGE from sender and check that receiver gets it."""
    message = config.TEST_MESSAGE
    receiver.ser.reset_input_buffer()
    sender.send_data(message + "\r\n")
    received = receiver.receive_data(timeout=3)

    if message in received:
        print(f"[5] {sender.name()} -> {receiver.name()}: '{message}' received")
        return True

    print(f"[X] {sender.name()} -> {receiver.name()}: sent '{message}', got '{received}'")
    return False


def disconnect_two_units(master, slave):
    """Close the Bluetooth link and bring both units back to command mode."""
    master.disconnect()
    slave.make_ready()
