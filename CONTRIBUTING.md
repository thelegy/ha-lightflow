# Contributing to Lightflow

See the [runtime architecture](ARCHITECTURE.md) for how Lightflow controls a lamp and the [decision records](adr.md) for why it works that way. Keep the [development version](AGENTS.md#versioning) unchanged for ordinary commits.

## Pull requests

Open a pull request against `main` for every change. Give it a semantic title such as `fix: preserve brightness during a color change`. GitHub uses the title as the commit subject when you **Squash and merge**, the only merge method enabled for this repository.

Wait for **Lightflow checks** to pass on the latest revision. Reviewdog shows Ruff lint and formatting errors as annotations on the affected lines. Address review feedback before merging and explain any findings you decline.

## Run the checks

Install [uv](https://docs.astral.sh/uv/) and run the same checks as [GitHub Actions](.github/workflows/ci.yml) from the repository root.

```sh
./test
uv run ruff check custom_components tests
uv run ruff format --check custom_components tests
```

To run only the automation action tests, use `./test tests/test_actions.py`.

Local tests use the Home Assistant pin in `pyproject.toml`. CI overrides it for the minimum in `hacs.json`, the latest stable release, and the newest beta or RC ahead of stable on PyPI. The minimum and stable must pass. Preview failures are advisory, and the preview test skips when no newer preview exists.

[HA compatibility](.github/workflows/ha-compatibility.yml) checks PyPI at minute 17 of each hour on `main`. It tests stable and preview independently, skipping releases that already passed that UTC day. A new release runs at the next check, failures retry hourly, and a missing cache entry simply runs the tests again.

Each failing target opens one issue assigned to the repository owner, with the version and run link. Preview issues carry the `early-warning` label. Repeated failures stay silent. A passing scheduled test closes its issue, while a skipped preview leaves it open. Enable GitHub issue assignment notifications to receive these alerts independently of Actions notifications.

To run compatibility checks manually, choose **Actions → HA compatibility → Run workflow**. Manual runs always test the minimum, stable and any available preview. Leave the checkbox off for a read-only run. Selecting it simulates two consecutive preview failures and a recovery using one real test issue assigned to the owner. The test uses a separate marker so it leaves scheduled issues alone.

The tests run Home Assistant with simulated lights and switches. We've tested on Core 2026.12.0 and 2026.12.2. To check a physical bulb's firmware, try the [30-second bulb trial](README.md#run-a-30-second-bulb-trial). One tested bulb visibly reversed an eight-second fade halfway through.

## Install main and restart Home Assistant

Use this script to try the latest commit on `main` with an existing [Marketplace installation](README.md#install-and-configure). The script installs `main` on every run. **It restarts all of Home Assistant only when Marketplace reports a different installed version.** For `main`, that version is the commit ID.

1. In **Settings → Automations & scenes → Scripts**, create an empty script and open **⋮ → Edit in YAML**.
2. Paste [restart-after-lightflow-update.yaml](examples/restart-after-lightflow-update.yaml) and save it. Running this helper directly restarts Home Assistant unconditionally.
3. Create a second script with [update-main.yaml](examples/update-main.yaml), or replace your existing update script. Check that `restart_script` matches the helper's entity ID and `lightflow_update` matches the update entity on Lightflow's Marketplace device page.
4. Run **Update Lightflow from main** as an administrator when a restart is convenient. If either entity is unavailable, the helper is busy, or installation fails, the script stops. If Marketplace cannot report both installed versions, the script skips the restart.

When the commit changes, the update script starts the helper with `script.turn_on` and returns. The helper waits five seconds before requesting a restart so the UI has time to receive the update result before it disconnects.

If the UI reports an error and Home Assistant restarts, check the installed commit in Marketplace before retrying. Use the update script's trace to check installation and the helper's trace or Home Assistant logs to investigate restart failures.
