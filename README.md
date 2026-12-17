<img src="logo.svg" width="64" alt="">

# Lightflow

A design and executable prototype for a Home Assistant integration that turns ordinary dimmable lights with native fades into virtual lamps. Each lamp can follow the sun, play a scene, and respond to temporary requests without losing its place.

**Status** · Design prototype. No Home Assistant installation, device control, or network access required. The custom component is still to be built.

[Architecture and interaction rules](ARCHITECTURE.md) · [Reference model](model.py) · [Tests](test_model.py)

Run with Python 3.10+ from the repository root.

```sh
python3 model.py
python3 -m unittest -v
```

With uv, use `uv run --no-project python model.py` and `uv run --no-project python -m unittest -v`.

## What to look for

A scene rises from 20% to 80% in 30 seconds and fades back over the next 30. Motion requests 90% at second 18. The bell requests full brightness and a fixed white at second 24.

| Second | Visible source | Lamp | Three bulb levels (0–255) |
| ---: | --- | ---: | --- |
| 12 | Scene | 44% | 255, 82, 0 |
| 18 | Motion | 90% | 255, 255, 179 |
| 24 | Doorbell | 100% | 255, 255, 255 |
| 25 | Doorbell, motion expires | 100% | 255, 255, 255 |
| 27 | Scene | 74% | 255, 255, 56 |
| 30 | Scene | 80% | 255, 255, 102 |

The model computes logical targets. A physical lamp takes time to reach them. The tests cover arbitration, hidden expiry, inhibition, independent white control, loop phase and native fade boundaries. Color tracks, solar input, device feedback, persistence and Home Assistant entities are design work only.
