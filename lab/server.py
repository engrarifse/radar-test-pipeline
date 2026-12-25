"""The virtual bench. Two devices, each with its own network port, like in a real lab.

Port 1, signal generator: SCPI commands, the common language of measuring instruments (IEEE 488.2, SCPI-99).
Port 2, radar: one question in each line, one answer as JSON.

    python -m lab.server --software 1.0
"""
import argparse
import json
import re
import socketserver
import threading
from dataclasses import asdict

import numpy as np

from radar.physics import RANGE_MAX, SPEED_MAX, Echo, receive
from radar.processing import detect, version

ECHOES = 4
LIMITS = {"RANG": (1.0, RANGE_MAX - 6), "SPE": (-SPEED_MAX, SPEED_MAX), "RCS": (-30.0, 40.0), "ANGL": (-60.0, 60.0)}
FIELD = {"RANG": "range", "SPE": "speed", "RCS": "rcs", "ANGL": "angle"}
LONG = {"RANGE": "RANG", "SPEED": "SPE", "ANGLE": "ANGL", "STATE": "STAT", "FLICKER": "FLIC", "OUTPUT": "OUTP", "SYSTEM": "SYST", "ERROR": "ERR"}


class Generator:
    """The part that understands SCPI. It has no network code, so it can be tested directly."""

    def __init__(self, seed=None):
        self.random, self.lock = np.random.default_rng(seed), threading.Lock()
        self.reset()

    def reset(self):
        self.echoes = [Echo(100.0) for _ in range(ECHOES)]
        self.on, self.output, self.flicker, self.errors = [False] * ECHOES, False, False, []

    def fail(self, code, text):
        if len(self.errors) < 20:
            self.errors.append(f'{code},"{text}"')

    def line(self, text):
        """One line can hold several commands with ; between them. Returns the answers or None."""
        with self.lock:
            answers = [a for part in text.split(";") if part.strip() and (a := self.command(part.strip())) is not None]
        return ";".join(answers) if answers else None

    def command(self, text):
        head, _, value = text.partition(" ")
        head, value, question = head.upper().lstrip(":").rstrip("?"), value.strip(), text.split(" ")[0].endswith("?")
        head = ":".join(LONG.get(p, p) for p in head.split(":"))
        if head == "*IDN" and question:
            return "Example,Virtual Echo Generator,0001,1.0"
        if head == "*OPC" and question:
            return "1"
        if head in ("*RST", "*CLS") and not question:
            self.reset() if head == "*RST" else self.errors.clear()
            return None
        if head == "SYST:ERR" and question:
            return self.errors.pop(0) if self.errors else '0,"No error"'
        if head in ("OUTP", "FLIC"):
            name = {"OUTP": "output", "FLIC": "flicker"}[head]
            return str(int(getattr(self, name))) if question else self.switch(value, lambda v: setattr(self, name, v))
        if (m := re.fullmatch(r"ECHO(\d+):(\w+)", head)) and 1 <= int(m[1]) <= ECHOES:
            place, key = int(m[1]) - 1, m[2]
            if key == "STAT":
                return str(int(self.on[place])) if question else self.switch(value, lambda v: self.on.__setitem__(place, v))
            if key in LIMITS:
                if question:
                    return f"{getattr(self.echoes[place], FIELD[key]):.6g}"
                return self.number(value, LIMITS[key], lambda v: setattr(self.echoes[place], FIELD[key], v))
        return self.fail(-113, "Undefined header")

    def switch(self, value, use):
        if value.upper() not in ("ON", "OFF", "1", "0"):
            return self.fail(-224, "Illegal parameter value")
        use(value.upper() in ("ON", "1"))
        return None

    def number(self, value, limits, use):
        try:
            v = float(value)
        except ValueError:
            return self.fail(-104, "Data type error")
        if not limits[0] <= v <= limits[1]:   # also refuses nan
            return self.fail(-222, "Data out of range")
        use(v)
        return None

    def air(self):
        """The samples that the radar receives now."""
        with self.lock:
            echoes = [e for e, on in zip(self.echoes, self.on) if on and self.output]
            return receive(echoes, self.random, self.flicker)


class Radar:
    def __init__(self, generator, software):
        self.generator, self.software = generator, version(software)

    def line(self, text):
        words = text.split()
        if words == ["version"]:
            return json.dumps({"version": self.software.name})
        if len(words) == 2 and words[0] == "measure" and words[1].isdigit() and 1 <= int(words[1]) <= 1000:
            return json.dumps({"measurements": [[asdict(t) for t in detect(self.generator.air(), self.software)] for _ in range(int(words[1]))]})
        return json.dumps({"error": f"unknown command: {text[:50]}"})


class Bench:
    """Both devices on free ports of this computer."""

    def __init__(self, software="1.0", seed=None, ports=(0, 0)):
        self.generator = Generator(seed)
        self.servers = []
        for device, port in zip((self.generator, Radar(self.generator, software)), ports):
            class Talk(socketserver.StreamRequestHandler):
                answer = device.line

                def handle(self):
                    while line := self.rfile.readline(4096):
                        reply = type(self).answer(line.decode("ascii", "replace").strip())
                        if reply is not None:
                            self.wfile.write(reply.encode() + b"\n")

            class Server(socketserver.ThreadingTCPServer):
                daemon_threads, allow_reuse_address = True, False

            Talk.answer = staticmethod(device.line)
            self.servers.append(Server(("127.0.0.1", port), Talk))
            threading.Thread(target=self.servers[-1].serve_forever, daemon=True).start()
        self.ports = [s.server_address[1] for s in self.servers]

    def stop(self):
        for s in self.servers:
            s.shutdown()
            s.server_close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="python -m lab.server")
    parser.add_argument("--software", default="1.0")
    parser.add_argument("--ports", type=int, nargs=2, default=(5025, 5026))
    args = parser.parse_args()
    bench = Bench(args.software, ports=args.ports)
    print(f"Generator on port {bench.ports[0]}, radar on port {bench.ports[1]}. Stop with Ctrl+C")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        bench.stop()
