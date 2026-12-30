"""
packet.py
The format of one packet in the experiments.

A packet is one line of text:
    S1,000017,xxxxxxx\n
    |  |      |
    |  |      +-- filler, so that every packet has the same size
    |  +-- packet number
    +-- who sent it ("M", "S1", "S2", ...)
"""


def make_packet(source, number, size):
    """Build a packet of exactly `size` bytes (the last one is \\n)."""
    text = f"{source},{number:06d},"
    while len(text) < size - 1:
        text = text + "x"
    return text + "\n"


def read_packet(text, size):
    """Read a received line (without the \\n).
    Return (source, number), or (None, None) if the line is not a correct packet."""
    parts = text.split(",")
    if len(parts) != 3:
        return None, None
    source = parts[0]
    if not parts[1].isdigit():
        return None, None
    number = int(parts[1])
    if text + "\n" != make_packet(source, number, size):
        return None, None          # damaged on the way
    return source, number
