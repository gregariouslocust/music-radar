"""Map free-form genre tags onto our main genres and subgenres."""
from __future__ import annotations

import json
from pathlib import Path

from parse import norm


class Taxonomy:
    def __init__(self, path: Path):
        data = json.loads(path.read_text())
        self.tree: dict[str, list[str]] = {}
        # alias (normalized) -> (main, sub or None)
        self.lookup: dict[str, tuple[str, str | None]] = {}
        for main, spec in data.items():
            if main.startswith("_"):
                continue
            self.tree[main] = list(spec.get("subgenres", {}).keys())
            for alias in [main, *spec.get("aliases", [])]:
                self.lookup.setdefault(norm(alias), (main, None))
            for sub, aliases in spec.get("subgenres", {}).items():
                for alias in [sub, *aliases]:
                    # Subgenre aliases win over a main-genre alias with the same name.
                    key = norm(alias)
                    if key not in self.lookup or self.lookup[key][1] is None:
                        self.lookup[key] = (main, sub)
        self._by_length = sorted(self.lookup, key=len, reverse=True)

    def match_tag(self, tag: str) -> tuple[str, str | None] | None:
        t = norm(tag)
        if not t:
            return None
        if t in self.lookup:
            return self.lookup[t]
        padded = f" {t} "
        for alias in self._by_length:
            if len(alias) >= 3 and f" {alias} " in padded:
                return self.lookup[alias]
        return None

    def classify(self, tags: list[str], hint: str | None = None) -> tuple[list[str], list[str]]:
        mains: list[str] = []
        subs: list[str] = []
        for tag in tags:
            hit = self.match_tag(tag)
            if not hit:
                continue
            main, sub = hit
            if main not in mains:
                mains.append(main)
            if sub and sub not in subs:
                subs.append(sub)
        if not mains and hint and hint in self.tree:
            mains.append(hint)
        return mains, subs
