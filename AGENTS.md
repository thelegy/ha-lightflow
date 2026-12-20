# Lightflow

## Pull requests

Work on a branch and open a pull request against `main`. Follow the
[merge checks](CONTRIBUTING.md#pull-requests) before merging. A green check
alone does not grant permission to merge.

## Versioning

Keep the version in `custom_components/lightflow/manifest.json` at
`<next-release>-dev` throughout development, for example `0.6.0-dev`.
Use the Git commit to identify an individual snapshot. Leave the version
unchanged for ordinary feature, fix, and documentation commits.

Reserve version changes for manually triggered release workflows unless the
maintainer explicitly requests a change. Publish beta or release candidate
builds only when requested. After a stable release, set the manifest to the
next development version, for example `0.7.0-dev` after `0.6.0`.
