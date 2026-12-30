# Contributing to Lightflow

See the [runtime architecture](ARCHITECTURE.md) for how Lightflow controls a lamp and the [decision records](adr.md) for why it works that way.

## Pull requests

When opening a pull request, target `main` and give it a semantic title such as `fix: preserve brightness during a color change`. GitHub uses the title as the commit subject when you **Squash and merge**, the only merge method enabled for this repository.

Wait for **Lightflow checks** to pass on the latest revision. Reviewdog annotates Ruff findings, Oxlint findings for handwritten JavaScript and TypeScript, and TypeScript diagnostics for the engine, panel and animation examples. Address review feedback before merging and explain any findings you decline. Passing checks alone do not authorize a merge.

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

The tests run Home Assistant with simulated lights and switches. We've tested on Core 2026.12.0 and 2026.12.2.

## Install main and restart Home Assistant

Use this script to try the latest commit on `main` with an existing [Marketplace installation](README.md#install-and-configure). The script installs `main` on every run. **It restarts all of Home Assistant only when Marketplace reports a different installed version.** For `main`, that version is the commit ID.

1. In **Settings → Automations & scenes → Scripts**, create an empty script and open **⋮ → Edit in YAML**.
2. Paste [update-main.yaml](examples/update-main.yaml). Replace `update.lightflow` with the update entity ID on Lightflow's Marketplace device page if yours differs.
3. Save and run the script as an administrator when a restart is convenient. If the entity is unavailable or installation fails, the script stops before the restart.

Run the script again to pick up later commits. If Marketplace cannot report the installed version before or after installation, the script skips the restart.

## Build the Lightflow panel

Use Node.js 24 and run `npm ci` followed by `npm run build` in `frontend/`. The build type-checks the Lit components and writes the bundled module to `custom_components/lightflow/panel.js`. Commit it with frontend changes so manual and Marketplace installations work without Node.js.


## Build and check the engine and animation runtime

With Node.js 24, run these commands from the repository root.

```sh
npm ci --prefix animations
npm run check --prefix animations
npm ci --prefix frontend
frontend/node_modules/.bin/tsc --noEmit -p engine
frontend/node_modules/.bin/tsc --noEmit -p frontend
frontend/node_modules/.bin/oxlint --deny-warnings engine frontend animations custom_components/lightflow \
  --ignore-pattern '**/panel.js' --ignore-pattern 'custom_components/lightflow/engine.js' \
  --ignore-pattern 'custom_components/lightflow/animations/{transpile,v1}.js'
npm run runtime --prefix frontend
node --test engine/tests/*.test.mjs
git diff --exit-code -- custom_components/lightflow/engine.js custom_components/lightflow/animations
```

Edit the [engine source](engine/README.md) and commit the regenerated `custom_components/lightflow/engine.js` with it. The same build bundles the [animation SDK](engine/animation/sdk.ts) into `custom_components/lightflow/animations/v1.js` and produces the type stripper, QuickJS WASM and license notices. Commit any changes to those assets alongside dependency changes. The final command checks a clean checkout for drift, as CI does. Run `./test` after rebuilding to exercise both the packaged engine and the isolated animation worker.
