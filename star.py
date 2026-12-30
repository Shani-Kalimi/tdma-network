"""
star.py
Builds and closes the star network in Multi-Drop mode (manual chapter 4, p.31-34):

            M            master: what it sends goes to ALL slaves
         /  |  \
       S1   S2  S3       slaves: what a slave sends goes ONLY to the master

How it connects (manual Table 4-2, "manual connection"):
    master: AT+MULTI,1  (reboots into Multi-Drop mode)
    every slave: AT+BTSCAN  (waits for a connection)
    master: ATD<slave 1>  -> CONNECT,  +++,  ATD<slave 2> -> CONNECT,  +++,  ...
"""
import time


def build_star(master, slaves, connect_timeout):
    """Connect the master to all the slaves. Return True if the star works."""

    # Step 1: every unit answers AT.
    for unit in [master] + slaves:
        if not unit.make_ready():
            print(f"[X] {unit.name()}: no answer to AT")
            return False
    print("[1] All units answer AT")

    # Step 2: the master goes to Multi-Drop mode.
    lines, answer, seconds = master.send_command("AT+BTVER?")
    print(f"[2] Master firmware: {lines} {answer}")
    print("[2] Setting the master to Multi-Drop mode (AT+MULTI,1). It reboots ...")
    lines, answer, seconds = master.send_command("AT+MULTI,1", timeout=3)
    print(f"      answer to AT+MULTI,1: {lines} {answer}")
    time.sleep(2)
    if not master.wait_until_alive(15):
        # Second try: wake the master up and send the command again, wait longer.
        print("      no answer yet - trying again (+++ and AT+MULTI,1) ...")
        master.make_ready()
        lines, answer, seconds = master.send_command("AT+MULTI,1", timeout=3)
        print(f"      answer to AT+MULTI,1: {lines} {answer}")
        time.sleep(3)
        if not master.wait_until_alive(30):
            print("[X] The master did not answer after AT+MULTI,1 (2 tries).")
            print("    Check the master's power, turn it off and on, then run --restore.")
            return False
    lines, answer, seconds = master.send_command("AT+MLIST?")
    print(f"      answer to AT+MLIST?: {lines} {answer}")

    # Step 3: every slave goes to single mode (a unit in Multi-Drop mode acts as a
    # master and refuses to wait for a connection), then waits for the master.
    addresses = []
    for slave in slaves:
        lines, answer, seconds = slave.send_command("AT+MLIST?")
        if len(lines) > 0 and "SINGLE" not in lines[0]:
            print(f"[3] {slave.name()} is in '{lines[0]}' - setting it to single mode (AT+MULTI,0) ...")
            if not slave.set_multi_mode(0):
                print(f"[X] {slave.name()} did not answer after AT+MULTI,0")
                return False
        slave.make_ready()

        address = slave.get_address()
        if address is None:
            print(f"[X] {slave.name()}: could not read its Bluetooth address")
            return False
        addresses.append(address)

        wait_seconds = int(connect_timeout * (len(slaves) + 1))
        lines, answer, seconds = slave.send_command(f"AT+BTSCAN,3,{wait_seconds}")
        if answer != "OK":
            print(f"[X] {slave.name()}: AT+BTSCAN,3,{wait_seconds} failed. It answered: {lines} {answer}")
            return False
    print("[3] All slaves are waiting for the master")

    # Step 4: the master dials the slaves one after the other.
    for i in range(len(slaves)):
        slave = slaves[i]
        if i > 0:
            master.escape()     # back to command mode before the next ATD
        print(f"[4] {master.name()} dialing {slave.name()} ({addresses[i]}) ...")
        connected = False
        for attempt in [1, 2]:
            if attempt == 2:
                # Second try: stop the master's dialing, let the slave wait again, dial again.
                print(f"      no CONNECT - trying {slave.name()} once more ...")
                master.cancel()
                slave.make_ready()
                slave.send_command(f"AT+BTSCAN,3,{int(connect_timeout * 2)}")
            lines, answer, seconds = master.send_command(f"ATD{addresses[i]}")
            if answer != "OK":
                print(f"      ATD{addresses[i]}: the master answered {lines} {answer}")
                continue
            master_line = master.wait_for("CONNECT", connect_timeout)
            slave_line = slave.wait_for("CONNECT", 5)
            if master_line is not None and slave_line is not None:
                print(f"      {master_line}")
                connected = True
                break
        if not connected:
            print(f"[X] No CONNECT with {slave.name()} after 2 tries. "
                  f"Turn {slave.port} off and on, then run again.")
            return False

    # Step 5: check that data really goes the way the star should.
    if check_star(master, slaves):
        return True

    # The manual does not say how the master returns to data mode after the
    # last +++ in Multi-Drop. If the check failed, try ATO once.
    print("[!] Trying ATO and checking again ...")
    master.escape()
    master.send_command("ATO")
    time.sleep(1)
    return check_star(master, slaves)


def check_star(master, slaves):
    """The master's PING must reach every slave; every slave's PING must reach the master."""
    all_ok = True

    for slave in slaves:
        slave.ser.reset_input_buffer()
    master.send_data("PING-M\r\n")
    for slave in slaves:
        received = slave.receive_data(timeout=3)
        if "PING-M" in received:
            print(f"[5] {master.name()} -> {slave.name()}: received")
        else:
            print(f"[X] {master.name()} -> {slave.name()}: NOT received")
            all_ok = False

    for slave in slaves:
        master.ser.reset_input_buffer()
        message = "PING-" + slave.role
        slave.send_data(message + "\r\n")
        received = master.receive_data(timeout=3)
        if message in received:
            print(f"[5] {slave.name()} -> {master.name()}: received")
        else:
            print(f"[X] {slave.name()} -> {master.name()}: NOT received")
            all_ok = False

    return all_ok


def close_star(master, slaves):
    """Disconnect everything and set the master back to single mode,
    so that main.py works as before."""
    print("\nClosing the star: disconnecting and setting the master back to single mode ...")
    master.disconnect()                   # +++ and ATH (disconnects all the slaves)
    if master.set_multi_mode(0):
        print("Master is back in single mode.")
    else:
        print("[X] The master did not answer after AT+MULTI,0. "
              "Run: python characterization.py --restore")
    for slave in slaves:
        slave.make_ready()
