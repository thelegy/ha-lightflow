# Contributing to Lightflow

See the [runtime architecture](ARCHITECTURE.md) for how Lightflow controls a lamp and the [decision records](adr.md) for why it works that way. Keep the [development version](AGENTS.md#versioning) unchanged for ordinary commits.

## Pull requests

Open a pull request against `main` for every change. Wait for **Lightflow checks** to pass on the latest revision and address review findings before merging. CodeRabbit feedback is advisory. Explain any findings you decline. Use **Rebase and merge** to keep the commit history linear.

## Run the checks

Install [uv](https://docs.astral.sh/uv/) and run `./test` from the repository root. To run just the interruption scenario, use `./test tests/test_actions.py`.

Run `uv run ruff check custom_components tests` and `uv run ruff format --check custom_components tests` for lint and formatting. Each CI run resolves dependencies from `pyproject.toml` in a fresh checkout. Home Assistant does not use the local `uv.lock` when loading Lightflow.

The tests run Home Assistant with simulated lights and switches. We've tested on Core 2026.12.0 and 2026.12.2. To check a physical bulb's firmware, try the [30-second bulb trial](README.md#run-a-30-second-bulb-trial). One tested bulb visibly reversed an eight-second fade halfway through.

## Install main and restart Home Assistant

Use this script to try the latest commit on `main` with an existing [Marketplace installation](README.md#install-and-configure). **Running it restarts all of Home Assistant after installation**, even if you're already on the latest commit.

1. In **Settings → Automations & scenes → Scripts**, create an empty script and open **⋮ → Edit in YAML**.
2. Paste [update-main.yaml](examples/update-main.yaml). Replace `update.lightflow` with the update entity ID on Lightflow's Marketplace device page if yours differs.
3. Save and run the script as an administrator when a restart is convenient. If the entity is unavailable or installation fails, the script stops before the restart.

This installs `main` once. Run the script again to pick up later commits.
