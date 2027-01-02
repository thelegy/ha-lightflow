# Contributing to Lightflow

See the [runtime architecture](ARCHITECTURE.md) for how Lightflow controls a lamp. Changes must follow the [architectural decisions](adr.md).

## Pull requests

When opening a pull request, target `main` and give it a semantic title such as `fix: preserve brightness during a color change`. GitHub uses the title as the commit subject when you **Squash and merge**, the only merge method enabled for this repository.

Wait for **Lightflow checks** to pass on the latest revision. CodeRabbit reviews behavior and can use failed CI logs to diagnose problems. Address review feedback before merging and explain any findings you decline. Passing checks alone do not authorize a merge.

Do not add code comments or docstrings. Keep existing comments until you address the design they explain.

## Versioning

Keep the version in `custom_components/lightflow/manifest.json` at
`<next-release>-dev` throughout development, for example `0.6.0-dev`.
Use the Git commit to identify an individual snapshot. Leave the version
unchanged for ordinary feature, fix, and documentation commits.

Reserve version changes for manually triggered release workflows unless the
maintainer explicitly requests a change. Publish beta or release candidate
builds only when requested. After a stable release, set the manifest to the
next development version, for example `0.7.0-dev` after `0.6.0`.

## Run the checks

Install [uv](https://docs.astral.sh/uv/), Node.js 24 and
[reviewdog](https://github.com/reviewdog/reviewdog#installation). Run `npm ci`
from the repository root.

To check lint and formatting on added or edited lines, stage new files or use
`git add -N <path>` to include them, then run

```sh
git fetch origin main
npm run lint:pr
```

Run `npm run lint` to check the entire repository. Both commands fail on
any finding in scope, including warnings.

Run `./test` to test Home Assistant with simulated lights and switches. To run only the automation action tests, use `./test tests/test_actions.py`.

Each `./test` run asks uv for the latest compatible stable Home Assistant release, even if your local `uv.lock` lists an older version. To see which version ran, use `uv pip show homeassistant`.

CI tests the minimum in `hacs.json`, the latest stable release, and the newest beta or RC ahead of stable on PyPI. The minimum and stable must pass. Preview failures are advisory, and the preview test skips when no newer preview exists.

[HA compatibility](.github/workflows/ha-compatibility.yml) checks PyPI at minute 17 of each hour on `main`. It tests stable and preview independently, skipping releases that already passed that UTC day. A new release runs at the next check, failures retry hourly, and a missing cache entry simply runs the tests again.

Each failing target opens one issue assigned to the repository owner, with the version and run link. Preview issues carry the `early-warning` label. Repeated failures stay silent. A passing scheduled test closes its issue, while a skipped preview leaves it open. Enable GitHub issue assignment notifications to receive these alerts independently of Actions notifications.

To run compatibility checks manually, choose **Actions → HA compatibility → Run workflow**. Manual runs always test the minimum, stable and any available preview. Leave the checkbox off for a read-only run. Selecting it simulates two consecutive preview failures and a recovery using one real test issue assigned to the owner. The test uses a separate marker so it leaves scheduled issues alone.

## Install main and restart Home Assistant

Use this script to try the latest commit on `main` with an existing [Marketplace installation](README.md#install-and-configure). The script installs `main` on every run. **It restarts all of Home Assistant only when Marketplace reports a different installed version.** For `main`, that version is the commit ID.

1. In **Settings → Automations & scenes → Scripts**, create an empty script and open **⋮ → Edit in YAML**.
2. Paste [update-main.yaml](examples/update-main.yaml). Replace `update.lightflow` with the update entity ID on Lightflow's Marketplace device page if yours differs.
3. Save and run the script as an administrator when a restart is convenient. If the entity is unavailable or installation fails, the script stops before the restart.

Run the script again to pick up later commits. If Marketplace cannot report the installed version before or after installation, the script skips the restart.

## Build and check the panel and engine

Use Node.js 24 and run these commands from the repository root. The private
`@lightflow/engine` and `@lightflow/panel` workspaces share a lockfile and tooling.

```sh
npm ci
npm run typecheck
npm test
npm run build
git status --short --untracked-files=all -- custom_components/lightflow/dist
```

`npm test` runs the [engine tests](engine/tests) and [simulator tests](frontend/tests). Run `./test` after rebuilding
to exercise the packaged engine and collections in Home Assistant.

A full build deletes and recreates `custom_components/lightflow/dist/`. Keep
handwritten files outside that directory. The two narrower builds preserve
each other's outputs.

- `npm run build:panel` type-checks and packages the Lit panel, standalone simulator and browser worker in `custom_components/lightflow/dist/`. Both simulator views load the assets from the runtime build.
- `npm run build:runtime` runs [the runtime build](scripts/build-runtime.js). It packages the [engine](engine/README.md), animation SDK, type stripper, QuickJS WASM and license notices.

Commit changes to `dist/` alongside the source so installations work without
Node.js. CI runs a clean build and fails if any outputs are modified, added or
removed. The QuickJS license is copied from [its source](scripts/quickjs.LICENSE)
during the runtime build.

The [animation examples](animations/README.md) keep their own lockfile so authors
can copy the directory and work independently. The root type check includes them.
CI uses their pinned compiler. To check that setup locally, run
`npm ci --prefix animations` and `npm run check --prefix animations`.
