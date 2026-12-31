# LiveFeed Scanner

Checks a conveyor through one fixed camera and sounds an alarm for any item that is not the one that should be running, including the same packet in another flavour or size.

It has two parts:

| | Where | What it does |
|---|---|---|
| **[LiveFeed Dashboard](desktop/README.md)** ([සිංහල](desktop/README.si.md)) | A Windows PC and monitor beside the conveyor | Checks every item, shows rejects, sounds the alarm |
| **[LiveFeed Admin](admin/README.md)** | A small web server, used from a browser at the office | Add and change items, see the counts per day and month |

```
camera → Dashboard PC (factory) → https → Admin server ← browser (office)
```

The checking runs entirely on the factory PC, so the line keeps working without internet. The PC sends the counts and fetches new items by itself; no port has to be opened in the factory.

> **Beta.** Tested on simulated packets only. Not yet tested on real products, a real conveyor or a CCTV camera. It is a quality check, not a safety system.

The earlier Android app is no longer developed. Its last version stays available as [v1.0.0](https://github.com/mahimapaseda/LiveFeedScanner/releases/tag/v1.0.0).
