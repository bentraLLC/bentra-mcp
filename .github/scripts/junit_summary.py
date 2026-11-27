"""Markdown table of the container suite's results per area and platform, from the JUnit files
the release's test jobs upload (results/container-tests-<arch>/junit.xml).

    python3 .github/scripts/junit_summary.py results
"""

import sys
import xml.etree.ElementTree as ET  # noqa: S405 - our own pytest output
from collections import defaultdict
from pathlib import Path

AREAS = {
    "test_runtime": "Runtime (config, privileges, health, shutdown)",
    "test_protocol": "MCP protocol (HTTP transport)",
    "test_stdio": "MCP protocol (stdio transport)",
    "test_auth": "Authentication (AuthKit tokens, metadata)",
    "test_tenancy": "Tenant isolation (per-user, per-org tokens)",
}


def main(root: Path) -> None:
    files = sorted(root.glob("container-tests-*/junit.xml"))
    if not files:
        print("No container suite results (the test job did not run or uploaded nothing).")
        return
    # (area, arch) -> [passed, total]
    counts: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])
    arches = []
    for path in files:
        arch = path.parent.name.removeprefix("container-tests-")
        arches.append(arch)
        for case in ET.parse(path).iter("testcase"):  # noqa: S314
            module = case.get("classname", "").rsplit(".", 1)[-1]
            failed = any(case.find(tag) is not None for tag in ("failure", "error"))
            skipped = case.find("skipped") is not None
            entry = counts[(module, arch)]
            entry[1] += 1
            entry[0] += 0 if failed or skipped else 1
    print("| Container suite | " + " | ".join(arches) + " |")
    print("|---|" + "---|" * len(arches))
    for module, label in AREAS.items():
        cells = []
        for arch in arches:
            passed, total = counts.get((module, arch), [0, 0])
            mark = "pass" if total and passed == total else "**FAIL**" if total else "not run"
            cells.append(f"{mark} {passed}/{total}")
        print(f"| {label} | " + " | ".join(cells) + " |")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
