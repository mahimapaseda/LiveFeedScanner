# LiveFeed Dashboard (factory PC)

Watches a conveyor through one fixed camera. You choose the product that is running. Any other item sounds an alert, including the same packet in another flavour or size. සිංහල: [README.si.md](README.si.md)

> **Beta.** It has been tested on simulated packets only, not yet on real products, a real conveyor or a CCTV camera. Run your own check (below) before you rely on it. It is a quality check, not a safety system.

| Result | Screen | Sound |
|---|---|---|
| Right | Green | None |
| Reject | Red, with a picture | Beep |
| Not sure | Yellow, "Check" | A different beep |
| Not scanning (camera, AI or disk problem) | All red | Continuous alarm |

An item counts as right only when its required words are read, or its print matches what was taught. Everything else alerts.

## What you need

- Windows 10 or 11, 64-bit, 4 CPU cores with AVX2 (Intel i3 8th generation or similar), 8 GB RAM, an SSD. No graphics card.
- Microsoft Edge WebView2 Runtime. Windows 11 has it.
- A speaker, and a camera that gives an RTSP or HTTP video address.
- Gaps between items. Touching or stacked items give "not sure".

All checking happens on this PC, without internet. If you link it to LiveFeed Admin, the daily counts, product names and required words are sent there. Pictures of scanned items never leave the PC.

## Install

Download `LiveFeedDashboard-Setup-….exe` from [Releases](https://github.com/mahimapaseda/LiveFeedScanner/releases) and run it. The installer is not code-signed, so Windows shows a warning: choose **More info → Run anyway**. Turn off sleep in the Windows power settings.

## Set up

1. **Settings → Camera.** Enter the camera address, for example `rtsp://user:password@192.168.1.20:554/stream1`.
2. **Settings → Empty belt.** Clear the belt, let it run and press the button. Repeat this when the camera or the light moves.
3. **Settings → Scan area.** Mark only the belt.
4. **Products → New product → Teach from the belt.** Send the correct item through 10 times, turned both ways. You can add a photo instead, but teaching works better.
5. Check the **required words**. Keep the flavour and the weight ticked.
6. **Live.** Choose the product and press Start.

## Link to the office

In **Settings → LiveFeed Admin** enter the address and the factory key of your [Admin server](../admin/README.md). From then on, items are added, renamed and deleted at the office. Teaching on the belt stays here. Changes from the office arrive while the line is stopped. Without internet, scanning goes on and the counts are sent later.

## Sizes

To tell sizes apart when the weight is not printed, enter the real size once under **Settings → Real size**, before teaching.

## Check it with your products

Send at least 20 correct items and 20 of each wrong flavour and size. In **History**, mark each result as right or wrong, then save the report (CSV). About 300 wrong items without one miss are needed to claim 99% with confidence.

## Buying the camera

- Wired (PoE) IP camera with RTSP or ONVIF, 4 MP, 25 fps or more.
- **Manual shutter of 1/500 s or faster**, and manual focus. With automatic shutter, moving labels blur and cannot be read.
- Mounted straight above the belt, with a steady LED light.
- Borrow or try one camera before you buy, to find the view and distance you need.

## Measured so far

Simulated packets that differ only in flavour or weight:

| | Result |
|---|---|
| Wrong items passed as right | 0 of 56 |
| Correct items that alerted | 0 of 14 |
| Decision time on 4 slow cores | 213 ms typical, 454 ms at most |
| Memory, window included | about 1.2 GB |

That speed allows about 2 items per second. Each item should stay in view for at least 1 second.

## Limits

- If the flavour is not on the side facing the camera, no camera system can tell. You need a second camera.
- Sinhala words are not read. Labels with only Sinhala text are compared by their print, which is less certain.
- If the picture stops for more than half a second, items may have passed unseen. The app alerts and asks you to check them.
- The PIN stops accidental changes. It does not protect against someone who can use Windows on that PC. The camera password and the factory key are stored unencrypted in the data folder.

## Data

Products, settings and history are in `C:\ProgramData\LiveFeedScanner`. They stay when the program is removed. Use **Settings → Backup** to move to another PC.

## Develop

Python 3.12 on Windows, from this folder:

```
python -m venv .venv
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m tools.get_models
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m scanner
```

- `python -m tools.evaluate simulate` runs a simulated belt. `python -m tools.evaluate video FILE --product NAME` checks a recording.
- Installer: `.venv\Scripts\pyinstaller --noconfirm --distpath dist --workpath dist/work installer/app.spec`, then `ISCC /DVersion=2.0.0-beta installer\setup.iss` (Inno Setup 6).

How it works: items are found by comparing each picture with the empty belt, then followed so that each gives one decision. The three sharpest pictures are lined up with the taught picture. The required words are read with PP-OCR, and the print is compared with DINOv2. See [NOTICE.txt](NOTICE.txt) for licences.
