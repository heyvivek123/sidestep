"""Every computer has its own gradient."""

import json
import re
from pathlib import Path

import pytest

from sidestep import looks
from sidestep.config import LOOKS, Config, pick_look

OWN = "own:ff5500ff@0,2c7f904d@50,4d90b8ff@100;ecf7ff@95;07303f@90;round;22;100;100;100;100"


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


def test_an_orb_that_somebody_made_is_a_look():
    assert looks.is_look(OWN) and looks.is_own(OWN) and looks.is_look("teal") and not looks.is_own("teal")
    assert looks.colours(OWN) == ("#ecf7ff", "#ff5500", "#2c7f90", "#4d90b8") and looks.colours("teal") == looks.COLOURS["teal"]


@pytest.mark.parametrize("look", [
    "", "x", None, 5, [], {}, OWN + "\n", OWN + ";1", OWN.replace("round", "url(x)"), OWN.replace("ff5500", "FF55zz"), OWN.replace("own:", ""),
    "own:ff5500ff@0;ecf7ff@95;07303f@90;round;22;100;100;100;100",  # one colour is no gradient
    "own:" + ",".join(["ff5500ff@0"] * 9) + OWN[OWN.index(";"):], OWN.replace("@50", "@५०")])
def test_nothing_else_is_a_look(look):
    assert not looks.is_look(look)


def test_older_versions_get_one_that_they_know():
    before = json.dumps({"t": "desk", "look": OWN, "devices": [{"name": "teal", "look": "pine"}, {"look": OWN}]})
    after = json.loads(looks.plain(before))
    assert after["look"] == after["devices"][1]["look"] == looks.nearest(OWN) in LOOKS
    assert after["devices"][0] == {"name": "teal", "look": "pine"}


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
