"""Making another computer the main one, without pairing again.

The main computer gives the other one everything it needs: which computers there are and
where they stand, the shared settings, and what proves that they know each other. Then both
change roles. When they do not find each other that way, both go back to how it was.
"""

import asyncio
import copy
import time

from . import security
from .config import DEFAULTS, OPTIONS, free_spot
from .looks import is_look, is_own
from .protocol import ProtocolError

SINCE = (0, 21)  # the first version that can do this
WAIT = 20  # seconds to find each other
# The settings that are the same for all computers, which the main one keeps.
HANDED = ("edge_delay_ms", "keep_awake", "lock_together", "stay_full_screen", "ignore_corners", "edge_light",
          "orbs", "scenes", "scene", "sound", "mic", "camera", "earphones", "own_earphones")


class HandoverError(Exception):
    pass


class Handover:
    def __init__(self, engine):
        self.engine, self.config = engine, engine.config
        self._task = None
        self._notice = None  # (what went wrong, until when to show it)

    def notice(self):
        return self._notice[0] if self._notice and time.monotonic() < self._notice[1] else None

    # On the main computer

    async def give(self, host, link):
        """Make that computer the main one."""
        name = link.options["name"]
        if self._task and not self._task.done():
            raise HandoverError("The main computer is changing already.")
        if not link.speaks(SINCE):
            raise HandoverError(f"{name} needs the newest Rybbon first.")
        if any(t.status == "active" for t in self.engine.transfers.all):
            raise HandoverError("A file is still on its way. Try again once it has arrived.")
        link.ready = self.engine.loop.create_future()
        link.connection.send("ready")
        try:
            async with asyncio.timeout(4):
                answer = await link.ready
        except TimeoutError:
            raise HandoverError(f"{name} did not answer. Try again.") from None
        if answer.get("problem"):
            raise HandoverError(f"{name} may not use its own mouse and keyboard for this yet. Open Rybbon there to allow it.")
        fingerprint, port = answer.get("fingerprint"), answer.get("port")
        if not isinstance(fingerprint, str) or type(port) is not int:
            raise ProtocolError("malformed message")

        host.second.end()
        here = self.config["id"]
        settings = {key: self.config[key] for key in HANDED}
        others = {id_: l for id_, l in host.links.items() if id_ != link.id and l.speaks(SINCE)}
        tokens = {id_: security.new_nonce() for id_ in others}  # for the new main computer and each of the others
        x, y = link.options["x"], link.options["y"]
        devices = {here: {"look": self.config["look"], "name": self.config["name"], "os": self.engine.backend.os_name,
                          "token": link.options["token"], "x": -x, "y": -y,
                          "speed": 1.0, "scroll_speed": 1.0, "swap_ctrl_meta": link.options["swap_ctrl_meta"], "invert_scroll": False}}
        for id_, other in others.items():
            devices[id_] = {**other.options, "token": tokens[id_], "x": other.options["x"] - x, "y": other.options["y"] - y}

        place = {"look": link.options["look"], "name": name, "fingerprint": fingerprint, "port": port,
                 "address": link.connection.writer.get_extra_info("peername")[0],
                 "desk": {"id": link.id, "name": name, "look": link.options["look"], "os": link.options["os"], **settings,
                          "devices": [{"id": id_, **{k: v for k, v in d.items() if k != "token"}} for id_, d in devices.items()]}}
        for id_, other in others.items():
            other.connection.send("follow", id=link.id, host={**place, "token": tokens[id_]})
        link.connection.send("take", settings=settings, devices=devices)

        known = self.config["devices"]
        place |= {"token": link.options["token"], "options": {key: link.options[key] for key in OPTIONS}}
        changes = {"hosts": {**self.config["hosts"], link.id: place},
                   # Those that are off now do not hear of this. They are here again once this is the main computer again.
                   "devices": {id_: d for id_, d in known.items() if id_ != link.id and id_ not in others}}
        self._begin("guest", changes, link.id, WAIT,
                    f"{name} could not take over, so this is the main computer again. Check that the firewall there allows Rybbon.")

    # On the others

    def answer(self, connection):
        """Tell the main computer whether this one could take over, and how to know it again."""
        connection.send("ready", problem=self.engine.backend.problem(), fingerprint=self.engine.fingerprint, port=self.config["port"])

    def take(self, id_, m):
        """Become the main computer in place of that one."""
        settings, devices = {"orbs": self.config["orbs"], **m["settings"]}, m["devices"]  # versions before 0.24 have no orbs
        fits = lambda key, value: DEFAULTS[key] is None or type(value) is type(DEFAULTS[key])
        if not all(key in settings and fits(key, settings[key]) for key in HANDED) or id_ not in devices \
                or not all(is_own(o["look"]) and isinstance(o["id"], str) and isinstance(o["name"], str) for o in settings["orbs"]):
            raise ValueError("bad settings")
        hosts = dict(self.config["hosts"])
        before = hosts.pop(id_).get("options")
        spots = {}
        for one, d in {**devices, **self.config["devices"]}.items():  # last, those from when this was the main computer before
            if one == self.config["id"] or one in spots:
                continue
            d = dict(d)
            if not isinstance(d["token"], str) or not is_look(d["look"]):
                raise ValueError("bad computer")
            if one == id_ and before:
                d |= before
            d["x"], d["y"] = free_spot(spots, (int(d["x"]), int(d["y"])))
            spots[one] = d
        changes = {**{key: settings[key] for key in HANDED}, "devices": spots, "hosts": hosts}
        # It waits longer than the other one, which has to be the main computer again before this one looks for it.
        self._begin("host", changes, id_, WAIT + 5, None)

    def follow(self, guest, id_, m):
        """Another computer is the main one from now on."""
        one, host = str(m["id"])[:64], dict(m["host"])
        if one == self.config["id"] or not all(isinstance(host[k], str) for k in ("name", "token", "fingerprint", "address", "look")):
            raise ValueError("bad computer")
        host["port"], host["instead"] = int(host["port"]), id_  # that one is forgotten once it is seen on the new desk
        self.config["hosts"][one] = host
        self.config.save()
        guest._follow(one)

    # Changing roles

    def _begin(self, role, changes, other, wait, problem):
        self._notice = None
        self._task = self.engine.loop.create_task(self._change(role, changes, other, wait, problem, self._task))

    async def _change(self, role, changes, other, wait, problem, last):
        await asyncio.sleep(0.3)  # so that the last messages arrive
        if last:
            await asyncio.wait([last])  # the change before may just be ending
        before = {key: copy.deepcopy(self.config[key]) for key in (*HANDED, "devices", "hosts", "role")}
        end = time.monotonic() + wait
        try:
            now = await self._become({**changes, "role": role})
        except Exception as e:
            print(f"changing the main computer: {e!r}", flush=True)
            now, end = self.engine.role, 0
        while not now or other not in now.connections():
            if self.engine.role is not now:
                return  # the person has chosen something else meanwhile
            if time.monotonic() > end:
                await self._become(before)
                self._notice = problem and (problem, time.monotonic() + 60)
                return
            await asyncio.sleep(0.1)

    async def _become(self, values):
        await self.engine._stop_role()
        self.config.data.update(values)
        self.config.save()
        await self.engine._start_role()
        return self.engine.role
