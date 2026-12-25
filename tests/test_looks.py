"""Every computer has its own gradient."""

import json
import re
from pathlib import Path

from sidestep.config import LOOKS, Config, pick_look


def test_looks_are_random_and_unique_until_they_run_out():
    orders = set()
    for _ in range(20):
        used = []
        for _ in LOOKS:
            used.append(pick_look(used))
        assert sorted(used) == sorted(LOOKS)
        orders.add(tuple(used))
    assert len(orders) > 1
    assert pick_look([*LOOKS, *LOOKS[1:]]) == LOOKS[0]


def test_computers_paired_before_looks_get_one_and_keep_it(tmp_path):
    devices = {str(n): {"name": "PC"} for n in range(5)}
    (tmp_path / "config.json").write_text(json.dumps({"devices": devices}))
    first = Config(tmp_path)
    looks = [first["look"], *(d["look"] for d in first["devices"].values())]
    assert len(set(looks)) == 6
    again = Config(tmp_path)
    assert looks == [again["look"], *(d["look"] for d in again["devices"].values())]


def test_every_look_is_drawn():
    ui = Path(__file__).parent.parent / "sidestep/ui"
    css, balls, app = ((ui / name).read_text("utf-8") for name in ("shared.css", "orbs.js", "app.js"))
    assert all(re.search(rf"^\.{look} {{ background: ", css, re.M) for look in LOOKS)
    assert all(re.search(rf'^  {look}: \[("#[0-9a-f]{{6}}",? ?){{6}}\],$', balls, re.M) for look in (*LOOKS, "offline"))
    assert json.loads(re.search(r"^const LOOKS = (\[.*\]);$", app, re.M)[1]) == list(LOOKS)


def test_a_second_screen_asks_for_all_of_its_pixels():
    """The window has no margin by the time it says how large a picture it wants. Else that would be stretched, and blurred."""
    page = (Path(__file__).parent.parent / "sidestep" / "ui" / "peek.js").read_text("utf-8")
    assert re.search(r"^shape\(\);$", page, re.M).start() < re.search(r"^follow\(\);$", page, re.M).start()
