"""Create a disposable onboarding study project with synthetic source files."""

import argparse
from pathlib import Path

_INVENTORY = '''import os


def inventory_total(groups):
    """Count available items in the selected inventory."""
    total = 0
    for group in groups:
        if group["active"]:
            for item in group["items"]:
                if item["available"]:
                    total += item["quantity"]
    return total
'''


def create_fixture(destination: Path, *, include_partial: bool = False) -> None:
    """Write the sample into a new directory without replacing existing files."""
    destination.mkdir(mode=0o700)
    (destination / "inventory sample.py").write_text(_INVENTORY, encoding="utf-8")
    (destination / "README.md").write_text(
        "# Inventory sample\n\nThis sample totals available items in active inventory groups.\n",
        encoding="utf-8",
    )
    if include_partial:
        (destination / "fixture.tf").write_text(
            'variable "warehouse" {\n  type = string\n}\n', encoding="utf-8"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="A new directory for the synthetic project.")
    parser.add_argument(
        "--include-partial", action="store_true", help="Include a local Terraform scope."
    )
    args = parser.parse_args()
    create_fixture(args.destination, include_partial=args.include_partial)


if __name__ == "__main__":
    main()
