"""Just enough of Ableton Live to load the real script and serve real HTTP.

Import this before ClaudeBridge. It puts fake "Live" and "_Framework" modules
in sys.modules. It shows that the plumbing works; it does not show that Live
itself behaves the way these fakes do.
"""
import importlib
import os
import sys
import threading
import types
from types import SimpleNamespace as NS


class ControlSurface:
    def __init__(self, c_instance):
        self._c_instance = c_instance
        self.logged = []
        self.shown = []

    def song(self):
        return self._c_instance.song

    def log_message(self, text):
        self.logged.append(text)

    def show_message(self, text):
        self.shown.append(text)

    def request_rebuild_midi_map(self):
        self.rebuilds = getattr(self, "rebuilds", 0) + 1

    def disconnect(self):
        pass


browser = NS(loaded=[])
browser.load_item = lambda item: browser.loaded.append(item.name)
for category in ("audio_effects", "instruments", "midi_effects", "plugins", "drums",
                 "sounds", "samples", "packs", "user_library"):
    setattr(browser, category, NS(children=[]))
browser.audio_effects.children = [
    NS(name=n, is_folder=False, uri="query:" + n, children=[]) for n in ("EQ Eight", "Reverb")]

Live = types.ModuleType("Live")
Live.Application = NS(get_application=lambda: NS(browser=browser))
Live.MidiMap = NS(MapMode=NS(absolute=0), forwarded=[], mapped=[])
Live.MidiMap.forward_midi_cc = lambda *a: Live.MidiMap.forwarded.append(a)
Live.MidiMap.map_midi_cc = lambda *a: Live.MidiMap.mapped.append(a)
Live.Clip = NS(MidiNoteSpecification=lambda **kw: kw)

framework = types.ModuleType("_Framework")
framework_cs = types.ModuleType("_Framework.ControlSurface")
framework_cs.ControlSurface = ControlSurface
sys.modules.update({"Live": Live, "_Framework": framework,
                    "_Framework.ControlSurface": framework_cs})

# Load it the way Live does, as a package. The folder goes first on the path
# because other tests put the inner folder there.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "remote-script"))
module = importlib.import_module("ClaudeBridge.ClaudeBridge")

# Not the real 8766 to 8775: a Live that is open on this computer must not be
# found, changed or shadowed by the tests.
FIRST_PORT = 28766
module.PORTS = range(FIRST_PORT, FIRST_PORT + 10)


def param(name, value=0.0, original_name=None):
    return NS(name=name, original_name=original_name or name, value=value,
              min=0.0, max=1.0, is_enabled=True)


class Track(NS):
    pass


class Song(NS):
    def move_device(self, device, target, position):
        target.devices.remove(device)
        target.devices.insert(position, device)
        return position


def make_song():
    def track(name, midi=False):
        return Track(name=name, has_midi_input=midi, mute=False, solo=False, arm=False, color=0,
                     current_monitoring_state=1, clip_slots=[],
                     mixer_device=NS(volume=param("Volume", 0.8), panning=param("Pan"), sends=[]),
                     devices=[
                         NS(name="Reverb", type=1, is_active=True, can_have_chains=False,
                            parameters=[param("Device On", 1.0), param("Dry/Wet", 0.9)]),
                         NS(name="My Rack", type=1, is_active=True, can_have_chains=True,
                            parameters=[param("Device On", 1.0),
                                        param("Warmth", 0.2, "Macro 1"),
                                        param("Macro 2", 0.4),
                                        param("Chain Selector")])])
    return Song(tempo=120.0, signature_numerator=4, signature_denominator=4, is_playing=False,
                tracks=[track("Vocals"), track("Keys", midi=True)], return_tracks=[], scenes=[],
                view=NS(selected_track=None, selected_scene=None))


class RunningBridge:
    """The real script on a real port, with a thread standing in for Live's timer."""

    def __init__(self, bind_host="127.0.0.1", key_file="/nonexistent/key", live_responds=True):
        module.BIND_HOST = bind_host
        module.KEY_FILE = key_file
        module.ClaudeBridge._start_sample_scanner = lambda self: None
        self.song = make_song()
        self.script = module.ClaudeBridge(NS(song=self.song, handle=lambda: 7))
        self.live_responds = live_responds
        self.closed = False
        self._stop = threading.Event()
        self._timer = threading.Thread(target=self._tick, daemon=True)
        self._timer.start()

    @property
    def port(self):
        return self.script._port

    @property
    def log(self):
        return "\n".join(self.script.logged)

    def _tick(self):
        while not self._stop.wait(0.02):
            if self.live_responds:
                self.script.update_display()

    def close(self):
        self.closed = True
        self._stop.set()
        self._timer.join()
        self.script.disconnect()
