# SPDX-License-Identifier: GPL-3.0-or-later
"""Which public repository each published package comes from, and what the
package lists of the tree name. Shared by check-sources and
publish-package-files; the table is package-sources.json."""
from __future__ import annotations

import fnmatch
import json
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
TABLE = HERE / "package-sources.json"
FIELD = re.compile(r"^([A-Za-z0-9-]+): ?(.*)$", re.M)


def load(path=TABLE):
    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))


def paragraphs(text):
    for block in text.split("\n\n"):
        fields = dict(FIELD.findall(block))
        if fields:
            yield fields


def source_of(fields):
    """(source name, source version) of a binary package."""
    m = re.match(r"(\S+)(?: \((.*)\))?", fields.get("Source") or fields["Package"])
    return m[1], m[2] or fields["Version"]


def tag_of(source, version):
    """The git tag of a published version. Git allows neither ~ nor :."""
    return f"{source}/{version}".translate(str.maketrans("~:", "_%"))


def repository_of(source, table):
    for pattern, repo in table["repositories"].items():
        if fnmatch.fnmatchcase(source, pattern):
            return repo
    return None


def packages(tree, suite="*"):
    """Every binary package paragraph the suites of the tree (or one of them) name."""
    for index in sorted(pathlib.Path(tree).glob(f"dists/{suite}/*/binary-*/Packages")):
        yield from (f for f in paragraphs(index.read_text(encoding="utf-8")) if "Package" in f)


def files(tree, suite="*"):
    """{path in the tree: (size, sha256)} for the packages and their sources."""
    out = {f["Filename"]: (int(f["Size"]), f["SHA256"]) for f in packages(tree, suite)}
    for index in sorted(pathlib.Path(tree).glob(f"dists/{suite}/*/source/Sources")):
        for block in index.read_text(encoding="utf-8").split("\n\n"):
            folder = re.search(r"^Directory: (.+)$", block, re.M)
            sums = re.search(r"^Checksums-Sha256:\n((?: .+\n?)+)", block, re.M)
            for line in sums[1].splitlines() if folder and sums else ():
                digest, size, name = line.split()
                out[f"{folder[1]}/{name}"] = (int(size), digest)
    return out
