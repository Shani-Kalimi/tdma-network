# TDMA Network with Parani-SD1000

Fourth-year engineering project, Ben-Gurion University (p-2027-149).
Students: Shani Kalimi, Gal Idan. Supervisor: Prof. Ron Dabora.

A physical-layer TDMA network of four Bluetooth stations (Parani-SD1000).
All four units are connected to one PC through a USB-to-serial hub, and each
station runs its own software clock.

## Project stages

1. **Platform characterization** (current) - delay and jitter of every path,
   slot lengths and guard intervals, TDMA proof of concept.
2. **Distributed synchronization** - Equal Weights Algorithm (EWA).
3. **Error-correcting code** - binary linear block code (Hamming).

## Network

Multi-Drop star: one master (M) and three slaves (S1, S2, S3).
The master reaches all slaves; a slave reaches only the master.
In approach 2 (the one chosen) the master relays every slave packet to all
the other slaves, so every station hears every other station.

## Files

| File | What it does |
|---|---|
| `config.py` | All settings (ports, baud rate, packet size, experiment parameters) |
| `parani.py` | AT commands to one Parani unit |
| `port_finder.py` | Finds the Parani units on the COM ports |
| `star.py` | Builds and closes the Multi-Drop star |
| `listener.py` | Background reader with arrival timestamps |
| `packet.py` | Packet format, for example `S1,000017,xxxx` |
| `characterization.py` | Characterization experiments |
| `analyze.py` | Graphs and tables from the saved data |
| `at_terminal.py` | Interactive AT terminal for one unit |
| `main.py`, `link.py` | Basic two-unit link test |

## How to run

```
pip install -r requirements.txt

python characterization.py --restore
python characterization.py --experiment paths
python analyze.py
python characterization.py --experiment tdma
python characterization.py --experiment sizes
python characterization.py --experiment guard
python characterization.py --experiment startup
python analyze.py
```

Results are saved in `data/` (not in the repository).

## Hardware

- 4 x Parani-SD1000, firmware 2.0.8 (needed for Multi-Drop)
- Sunix 4-port USB-to-serial hub (Prolific PL2303)
- Serial line: 9600 baud, 8N1
