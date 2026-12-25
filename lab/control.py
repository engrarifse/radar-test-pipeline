"""Controls the bench. The generator is reached with PyVISA, the usual Python library for measuring instruments.
A real instrument with the same commands needs only another address."""
import json
import socket
from dataclasses import dataclass

import pyvisa


class InstrumentError(RuntimeError):
    pass


class EchoGenerator:
    def __init__(self, address):
        self.manager = pyvisa.ResourceManager("@py")
        self.device = self.manager.open_resource(address, read_termination="\n", write_termination="\n", timeout=5000)

    def ask(self, command):
        return self.device.query(command)

    def send(self, *commands):
        """Sends commands and asks after them if all were accepted. Without this question a typing mistake stays hidden."""
        self.device.write(";".join(commands))
        errors = []
        while not (answer := self.ask("SYST:ERR?")).startswith("0,"):
            errors.append(answer)
        if errors:
            raise InstrumentError(f"{'; '.join(commands)}: {', '.join(errors)}")

    def scene(self, *echoes, flicker=False):
        """echoes: dictionaries with range, speed, rcs, angle"""
        commands = ["*RST", f"FLIC {int(flicker)}"]
        for i, e in enumerate(echoes, 1):
            commands += [f"ECHO{i}:RANG {e['range']}", f"ECHO{i}:SPE {e.get('speed', 0)}", f"ECHO{i}:RCS {e.get('rcs', 10)}", f"ECHO{i}:ANGL {e.get('angle', 0)}", f"ECHO{i}:STAT ON"]
        self.send(*commands, "OUTP ON")

    def close(self):
        self.device.close()
        self.manager.close()


@dataclass(frozen=True)
class Found:
    range: float
    speed: float
    angle: float
    snr: float


class RadarLink:
    def __init__(self, host, port):
        self.link = socket.create_connection((host, port), timeout=120)
        self.file = self.link.makefile("rwb")

    def _ask(self, text):
        self.file.write(text.encode() + b"\n")
        self.file.flush()
        answer = json.loads(self.file.readline() or b'{"error": "no answer"}')
        if "error" in answer:
            raise InstrumentError(answer["error"])
        return answer

    def version(self):
        return self._ask("version")["version"]

    def measure(self, count=1):
        """A list of targets for each measurement."""
        return [[Found(**t) for t in one] for one in self._ask(f"measure {count}")["measurements"]]

    def close(self):
        self.file.close()
        self.link.close()
