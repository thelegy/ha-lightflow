"""Select the newest published beta or RC ahead of stable."""

import json
import sys

from packaging.version import Version

data = json.load(sys.stdin)
stable = Version(data["info"]["version"])
if sys.argv[1] == "stable":
    print(stable)
else:
    previews = (
        version
        for name, files in data["releases"].items()
        if (version := Version(name)) > stable
        and version.pre
        and version.pre[0] in {"b", "rc"}
        and any(not file["yanked"] for file in files)
    )
    print(max(previews, default="none"))
