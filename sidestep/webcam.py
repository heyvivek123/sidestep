"""Uses the camera of one computer on another, where it is one more camera to choose in any program.

The host decides which computers take part. The one that uses the camera fetches the pictures, in
the way that screens are looked at, and only while a program there wants them. So the camera is on
only then, or while the Camera page shows it.
"""

import asyncio
import io
import threading
from urllib.parse import unquote

from .protocol import ProtocolError
from .screens import ScreenError

SIZE = 1280, 720  # what the other programs get
GIVES, TAKES = ("macos", "linux"), ("windows", "linux")  # Linux is for the tests
LOOK = 4  # seconds between looks for cameras
SURE = .5  # seconds that a program must want it; one that only lists the cameras is quicker


def fitted(picture):
    """A JPEG as the pixels for other programs, cut to their shape: rows from the top, blue first."""
    from PIL import Image, ImageOps
    image = Image.open(io.BytesIO(picture)).convert("RGB")
    if image.size != SIZE:
        image = ImageOps.fit(image, SIZE, Image.Resampling.BILINEAR)
    return image.tobytes("raw", "BGR")


class Webcam:
    """This computer's part. On the host also the choice, and what the others say."""

    def __init__(self, engine):
        self.engine = engine
        self.names = {}  # computer id -> its cameras
        self.said = {}  # computer id -> (status, detail), from where it is used
        self.status, self.detail = "starting", ""  # while it is used here
        self._feeder = None

    # The choice, on the host

    def _ends(self):
        config = self.engine.config
        systems = {config["id"]: self.engine.backend.os_name, **{i: d["os"] for i, d in config["devices"].items()}}
        return [i for i, os in systems.items() if os in GIVES], [i for i, os in systems.items() if os in TAKES]

    def route(self):
        """The saved choice with ends that exist, or None without two computers that can do this."""
        here = self.engine.config["id"]
        saved = {"on": False, "from": None, "to": None, "device": "", **self.engine.config["camera"]}
        givers, takers = self._ends()
        if saved["from"] in givers and saved["to"] in takers and saved["from"] != saved["to"]:
            return saved
        pairs = [(a, b) for a in givers for b in takers if a != b]
        if not pairs:
            return None
        first, second = min(pairs, key=lambda pair: pair[0] == here)  # rather the camera of another one
        return {"on": False, "from": first, "to": second, "device": ""}

    def change(self, changes):
        route = self.route()
        if not route or not isinstance(changes, dict):
            raise ProtocolError("malformed message")
        givers, takers = self._ends()
        for key, value in changes.items():
            if key == "from" and value in givers or key == "to" and value in takers:
                route[key] = value
            elif key == "on":
                route[key] = bool(value)
            elif key == "device" and isinstance(value, str):
                route[key] = value[:200]
            else:
                raise ProtocolError("malformed message")
        if "from" in changes:
            route["device"] = changes.get("device", "")
        if route["from"] == route["to"]:
            raise ProtocolError("Choose two different computers.")
        self.engine.config["camera"] = route

    def heard_of(self, id_, m):
        """Another computer has said which cameras it has and how it goes there."""
        names, status, detail = m.get("names"), m.get("status"), m.get("detail")
        self.names[id_] = [str(name)[:200] for name in names[:20]] if isinstance(names, list) else []
        self.said[id_] = str(status)[:20], str(detail)[:300]

    def host_view(self):
        """What every window shows."""
        route, here, links = self.route(), self.engine.config["id"], self.engine.role.links
        if not route:
            return None
        givers, takers = self._ends()
        online = all(id_ == here or id_ in links for id_ in (route["from"], route["to"]))
        said = (self.status, self.detail) if route["to"] == here else self.said.get(route["to"], ("starting", ""))
        status, detail = ("off", "") if not route["on"] else said if online else ("waiting", "")
        return {**route, "names": self.names.get(route["from"], []), "givers": givers, "takers": takers,
                "status": status, "detail": detail}

    # Every computer

    def view(self):
        return self.engine.role.camera() if self.engine.role else None

    def lent(self):
        """The choice while this computer lends its camera, or an error."""
        view = self.view()
        if not view or not view["on"] or view["from"] != self.engine.config["id"]:
            raise ScreenError("The camera is turned off.")
        return view

    async def run(self):
        """Follow the choice for as long as this computer has its role."""
        here, backend = self.engine.config["id"], self.engine.backend
        looked, forgotten, told = 0.0, False, None
        try:
            while True:
                view = self.view()
                if view:  # else the host is away, and it is not known
                    used = view["on"] and view["to"] == here
                    if used and not (self._feeder and self._feeder.alive(view["from"])):
                        await self._stop_feeding()
                        self._feeder, forgotten = _Feeder(self, view["from"]), False
                    elif not used:
                        await self._stop_feeding()
                        if not forgotten:
                            forgotten = True
                            try:
                                await asyncio.to_thread(backend.forget_camera)
                            except OSError as e:
                                print(f"The camera could not be taken off the lists: {e}")
                    now = asyncio.get_running_loop().time()
                    if view["on"] and view["from"] == here and now - looked > LOOK:
                        looked = now
                        self.names[here] = await asyncio.to_thread(backend.webcams)
                    says = {"names": self.names.get(here, []), "status": self.status, "detail": self.detail}
                    connection = self.engine.role.main_connection()
                    if connection and (connection, says) != told:
                        told = connection, says
                        connection.send("camera", **says)
                await asyncio.sleep(.3)
        finally:
            await asyncio.shield(self._stop_feeding())

    async def _stop_feeding(self):
        feeder, self._feeder = self._feeder, None
        if feeder:
            await asyncio.to_thread(feeder.stop)


class _Feeder:
    """Carries the pictures into the camera that other programs see. Has a thread of its own."""

    def __init__(self, webcam, of):
        self._webcam, self._of = webcam, of
        self._over = threading.Event()
        webcam.status, webcam.detail = "starting", ""
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def alive(self, of):
        return self._of == of

    def stop(self):
        self._over.set()
        self._thread.join(5)

    def _say(self, status, detail=""):
        self._webcam.status, self._webcam.detail = status, detail

    def _run(self):
        while not self._over.is_set():
            try:
                camera = self._webcam.engine.backend.virtual_camera()
            except (ScreenError, OSError) as e:
                self._say("failed", str(e))
                self._over.wait(3)
                continue
            try:
                self._feed(camera)
            finally:
                camera.close()

    def _feed(self, camera):
        screens = self._webcam.engine.screens
        while not self._over.is_set():
            if not camera.used() or self._over.wait(SURE) or not camera.used():
                self._say("ready")
                self._over.wait(.15)
                continue
            number, status = 0.0, ""
            while camera.used() and not self._over.is_set():
                try:
                    about, picture = screens.look(self._of, number, "", status, SIZE[0], "camera")
                except (TimeoutError, RuntimeError):  # RuntimeError: the app is closing
                    self._over.wait(.5)
                    continue
                number, status = float(about["X-Number"]), about["X-Status"]
                if picture:
                    camera.send(fitted(picture))
                self._say({"starting": "starting", "failed": "failed"}.get(status, "live"), unquote(about["X-Detail"]))
