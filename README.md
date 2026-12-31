# CSI presence detection

Room presence detection using WiFi. ESP32-S3 boards read the Channel State Information (CSI) from an ordinary 2.4 GHz router, a Python backend works out whether someone is in the room, and a React dashboard shows it live. No cameras or wearables, so nothing in the room can see anyone.

![Dashboard with two nodes online, the motion level, the vitals readout and the 3D room view](docs/dashboard.png)

In my own testing, presence picked people up and cleared when they left, but I haven't measured it on recorded real sessions yet (see [Results](#results)). The position marker on the dashboard doesn't track the person: the method behind it can't work, for the reason in [How it works](#how-it-works). The breathing and heart rate shown on the dashboard aren't reliable on this hardware; see [Limitations](#limitations).

This project doesn't do pose estimation. The figure in the 3D view is a marker, not a tracked body.

## What it can do

| Feature | Status |
|---|---|
| Presence (is anyone in the room) | Works in informal testing; not measured on real recordings |
| Motion level | Works |
| Position | Doesn't work yet |
| Breathing rate | Experimental |
| Heart rate | Not reliable (weak signal capture on the ESP32s) |

## How it works

```
WiFi router -> ESP32-S3 nodes -> UDP -> Python backend -> WebSocket -> React dashboard
```

Each ESP32 listens to the router's WiFi traffic and sends the CSI, the amplitude and phase of each WiFi subcarrier, to the backend over UDP.

For presence, the backend divides each CSI frame by its own average amplitude to cancel out the ESP32's automatic gain control, then measures how much each subcarrier changes over the last 60 frames (about 3-4 seconds). When that rises well above the empty-room level, which is learned separately for each node, the room counts as occupied. Live, this read about 0.45 with someone sitting still next to a node and about 0.08 with the room empty, while the first approach (averaging all the subcarriers together) gave the same reading either way.

For position, the backend turns each node's signal strength (RSSI) into a distance and combines the distances from all the nodes. This doesn't locate the person. The signal a node measures comes from the router, not the person, so its strength mostly says how far the node is from the router. It needs replacing with a sensor that measures the person directly, such as a mmWave radar that reports coordinates.

[docs/RESEARCH.md](docs/RESEARCH.md) covers how this was worked out, including the approaches that didn't work. [docs/TECHNICAL.md](docs/TECHNICAL.md) is the full technical write-up.

## Results

> **The numbers below come from simulated data, not real recordings.** I haven't recorded labeled sessions in a real room yet. `scripts/simulate_captures.py` generates them from a simple room model that's only roughly calibrated to the readings above. They show the evaluation works and they caught a real bug, but they aren't a measure of real-world accuracy. Once real sessions are recorded (see [Recording and evaluating](#recording-and-evaluating)), this table gets regenerated from them.

Test day only (day 2, 8 sessions). The two baselines had their thresholds picked on day 1. Scored every 0.25 s.

| Method | Precision | Recall | F1 | False alarms / h (empty room) | Median time to detect (s) |
|---|---|---|---|---|---|
| CSI variance detector (backend) | 96.4% | 99.5% | 97.9% | 30.00 | 0.50 |
| Mean amplitude (the first version) | 77.2% | 87.0% | 81.8% | 435.00 | 0.12 |
| RSSI standard deviation | 91.9% | 64.3% | 75.7% | 105.00 | 0.25 |

What this shows: on this data the detector notices people within half a second and keeps them for as long as they stay, and the false alarms it does raise are mostly the few seconds it takes to clear after someone leaves. The first run of this evaluation found a bug: the empty-room baseline crept up to meet anyone who stayed in the room, so they disappeared after 15-20 seconds and recall was 17%. The baseline now barely moves while a node reports someone, and `tests/test_backend.py` checks both that a person stays detected and that the room still clears afterwards. The two baselines raise false alarms constantly. None of this is checked on real recordings yet. Full tables, including results per session type, are in [docs/RESULTS.md](docs/RESULTS.md).

## Repository layout

```
CSI_prescence_detection/
├── backend/    FastAPI server: CSI decoding, presence detection, position, WebSocket
├── frontend/   Vite + React + Three.js dashboard
├── firmware/   ESP32 CSI node firmware (RuView v0.7.0) and prebuilt images
├── scripts/    Capture recorder, simulator and evaluation
├── tests/      Backend tests (pytest)
├── data/       samples/: one small simulated capture so the tools run out of the box
└── docs/       Research notes, technical write-up, results, dashboard screenshot
```

## Hardware

- One or more ESP32-S3 boards with 8 MB of flash (about $9 each). One is enough for presence; more cover the room better. The prebuilt images are for the S3. RuView's firmware also has an ESP32-C6 target, which I haven't tried.
- A 2.4 GHz WiFi router. The ESP32 only reads CSI on 2.4 GHz.
- A PC on the same network to run the backend and the dashboard.

## Room setup

This is an **example** layout, not a measured one. It matches the default `NODE_POSITIONS` in `backend/csi_bridge.py`. Measure your own room and update both.

```
          back wall (z = -5)
   +---------------------------------+
   | [1] (-4,-4)           [2] (4,-4)|
   |                                 |
   |              (0,0)              |      x: left/right, metres
   |                                 |      z: back/front, metres
   |                                 |      origin: centre of the room
   |         [3] (0, 4)        [R]   |      [R] = router
   +---------------------------------+
          front wall (z = 5)
```

- Room: about 10 x 10 m in the example. TODO: real dimensions.
- Nodes about 1 m off the floor, antennas pointing into the room. TODO: real heights.
- Router: a fixed channel (not "auto") at 20 MHz width, so the nodes never hop. TODO: record the channel used.
- People are easiest to detect between a node and the router, so spread the nodes around the router rather than next to it.

## Setup

```bash
git clone https://github.com/jonahgigi534-wq/CSI_prescence_detection.git
cd CSI_prescence_detection
```

Tested with Python 3.12 and Node 24.

### 1. Firmware

Flash the prebuilt images in `firmware/prebuilt/` (or build from source), then give each board your WiFi details and your PC's address:

```bash
cd firmware
python provision.py --port COM7 --ssid "YourWiFi" --password "YourPassword" \
  --target-ip 192.168.1.20 --node-id 1
```

Use `--node-id 2`, `3` and so on for the other boards. [firmware/README.md](firmware/README.md) has the flash command and the build steps.

### 2. Backend

```bash
cd backend
pip install -r requirements.txt
python main.py
```

It serves the API and WebSocket on port 4000 and listens for the ESP32s on UDP port 5005. Set where your nodes are in the room (in metres) in `NODE_POSITIONS` at the top of `csi_bridge.py`. Start it with the room empty, because each node learns its empty-room baseline from the first few seconds.

### 3. Dashboard

```bash
cd frontend
npm install
npm run dev
```

Then open http://localhost:5173.

## Recording and evaluating

Every capture is the raw UDP packets plus labels saying when the room was occupied. The format is described in `scripts/capture.py`. There are two ways to record:

- The dashboard's **Record Sessions** page records 60-second empty, sitting-still and walking sessions to `backend/data/captures/`.
- `python scripts/record_udp.py --label enter_leave --minutes 3` (with the backend stopped) records a session where you press Enter each time someone walks in or out.

Then score them. The last day recorded is the test set:

```bash
python scripts/eval.py backend/data/captures --out docs/RESULTS.md
```

Without hardware, generate the simulated set and evaluate that:

```bash
python scripts/simulate_captures.py
python scripts/eval.py data/simulated
```

Tests:

```bash
pip install -r requirements-dev.txt
pytest
```

## Limitations

- The empty-room baseline adapts very slowly (minutes) while someone is in the room. If the room itself gets noisier while it's occupied, for example a fan switched on, it can stay "occupied" for a few minutes after everyone leaves.
- No real evaluation yet. The results table is from simulated data; the only real numbers are a few readings I took while testing (see [docs/RESEARCH.md](docs/RESEARCH.md)).
- Breathing and heart rate aren't reliable. WiFi CSI amplitude can't pick up the chest movement from a heartbeat, which is under a millimetre, and the firmware's breathing and heart rate numbers are mostly noise: they still show values with nobody in the room. Breathing might be workable for someone sitting still with phase-based processing. Heart rate needs different hardware, such as a 60 GHz mmWave radar.
- Position doesn't work. The signal a node measures comes from the router, not the person, so its strength mostly says how far the node is from the router. Tuning won't fix that.
- Only CSI amplitude is used. The ESP32's phase readings are corrupted by frequency and timing offsets, so the backend ignores them for now.
- Placement matters. A person is easiest to detect when they're between a node and the router, and a badly placed node adds very little.
- Keep the nodes on one channel. If they hop between WiFi channels, the hopping looks like movement and causes false presence.
- The room sometimes flips back to occupied a few seconds after someone leaves. Channel hopping, or something moving near a node such as a fan, are the likely causes.
- Everything so far is one room and one person.

So why haven't I done anything to fix the vitals? The truth of the matter is, ESP32s at their core are simply too weak to accurately determine exact heart rate and breathing rate. The solution to this would be buying expensive equipment dedicated to processing heart rate, breathing rate, etc.

## Credits

The firmware is [RuView](https://github.com/ruvnet/RuView)'s ESP32 CSI node firmware, included unchanged under its MIT license ([firmware/LICENSE](firmware/LICENSE)). I started on an older RuView build that only let data from one node through. Version 0.7.0 fixes a bug where starting WiFi overwrote each board's node ID, so that's the version used here; [firmware/README.md](firmware/README.md) has the details. The backend, dashboard, scripts and tests were written for this project.

## License

MIT. See [LICENSE](LICENSE). The firmware keeps RuView's MIT license and copyright notice.
