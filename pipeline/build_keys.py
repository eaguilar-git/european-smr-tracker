"""Reads the milestone keys and labels from tracker_build/build_tracker.py, so the pipeline and the
build always agree on the ten project milestones."""
import ast
import os

_SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tracker_build", "build_tracker.py")


def _load():
    tree = ast.parse(open(_SRC, encoding="utf-8").read())
    for node in tree.body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "MILESTONES":
            return ast.literal_eval(node.value)
    raise RuntimeError("MILESTONES not found in build_tracker.py")


MILESTONES = _load()
MILESTONE_KEYS = [k for k, _ in MILESTONES]
MILESTONE_LABEL = dict(MILESTONES)
