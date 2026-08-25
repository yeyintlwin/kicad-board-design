"""Read a board's settings, and answer what a change to them costs.

    <KiCad>/bin/python.exe lib/config.py examples/<board>/design.toml
    <KiCad>/bin/python.exe lib/config.py examples/<board>/design.toml routing

The first form prints the pipeline: every stage, what it reads, how long it
takes, and what has to run again after it. The second names a settings section
and prints only the stages that section invalidates - so "I changed the grid,
what do I re-run" is one command and not a guess.

WHY SETTINGS ARE NOT IN THE SCRIPTS
Because changing a number should not mean opening a Python file, and because the
number that matters is usually the one nobody remembers is there. One file per
board, read by every stage.

WHY THE PIPELINE IS DESCRIBED IN DATA TOO
Because the expensive mistake is not a wrong value, it is re-running twenty
minutes of routing to test a one-second change. The table says which stages are
actually downstream of what was touched. Nothing else needs to run.

REUSE
Nothing here knows about any particular board. A new project writes its own
design.toml with the same section names and gets the same tooling.
"""

import os
import sys

try:
    import tomllib
except ImportError:                       # pragma: no cover - Python < 3.11
    tomllib = None


class Config(object):
    """A board's settings, with the pipeline that depends on them."""

    def __init__(self, path):
        if tomllib is None:
            raise RuntimeError("this needs Python 3.11 or newer for tomllib")
        self.path = os.path.abspath(path)
        self.dir = os.path.dirname(self.path)
        with open(self.path, "rb") as handle:
            self.data = tomllib.load(handle)
        self.stages = self.data.get("pipeline", [])

    # --- reading ----------------------------------------------------------

    def __getitem__(self, section):
        return self.data[section]

    def get(self, section, name, default=None):
        """One setting, by section and name.

        Missing values are an error unless a default is given: a typo in a
        config file should stop the run, not silently route the board with a
        clearance of None.
        """
        block = self.data.get(section)
        if block is None:
            if default is None:
                raise KeyError("no [%s] section in %s" % (section, self.path))
            return default
        if name not in block:
            if default is None:
                raise KeyError("no %s.%s in %s" % (section, name, self.path))
            return default
        return block[name]

    def section(self, name):
        return self.data.get(name, {})

    # --- the pipeline -----------------------------------------------------

    def stage(self, name):
        for entry in self.stages:
            if entry["name"] == name:
                return entry
        raise KeyError("no stage %r in %s" % (name, self.path))

    def affected_by(self, section):
        """Stages that have to run again after a change to this section.

        Follows the invalidation chain, so changing a placement setting reports
        the route that depends on it and everything the route invalidates in
        turn - in the order they must run.
        """
        direct = [entry["name"] for entry in self.stages
                  if section in entry.get("settings", [])
                  or any(s.split(".")[0] == section
                         for s in entry.get("settings", []))]
        wanted = set(direct)
        changed = True
        while changed:
            changed = False
            for entry in self.stages:
                if entry["name"] not in wanted:
                    continue
                for name in entry.get("invalidates", []):
                    if name not in wanted:
                        wanted.add(name)
                        changed = True
        return [entry["name"] for entry in self.stages if entry["name"] in wanted]

    def cost(self, names):
        return sum(self.stage(name).get("seconds", 0) for name in names)

    def describe(self, section=None):
        lines = []
        if section is None:
            lines.append("%-10s %8s  %s" % ("STAGE", "SECONDS", "RUN"))
            for entry in self.stages:
                lines.append("%-10s %8d  %s"
                             % (entry["name"], entry.get("seconds", 0),
                                entry.get("run", "")))
                if entry.get("note"):
                    lines.append("%-10s %8s  %s" % ("", "", entry["note"]))
            total = sum(e.get("seconds", 0) for e in self.stages)
            lines.append("")
            lines.append("everything from scratch: %d s" % total)
            lines.append("sections: %s"
                         % ", ".join(k for k in self.data if k != "pipeline"))
            return "\n".join(lines)

        names = self.affected_by(section)
        if not names:
            lines.append("nothing depends on [%s]" % section)
            return "\n".join(lines)
        lines.append("changing [%s] means running, in order:" % section)
        for name in names:
            entry = self.stage(name)
            lines.append("  %-10s %5d s   %s"
                         % (name, entry.get("seconds", 0), entry.get("run", "")))
        lines.append("total %d s" % self.cost(names))
        return "\n".join(lines)


def load(board_dir):
    """The config beside a board, by convention design.toml."""
    return Config(os.path.join(board_dir, "design.toml"))


def main():
    if len(sys.argv) < 2:
        print("usage: config.py <design.toml> [section]")
        return 2
    config = Config(sys.argv[1])
    print(config.describe(sys.argv[2] if len(sys.argv) > 2 else None))
    return 0


if __name__ == "__main__":
    sys.exit(main())
