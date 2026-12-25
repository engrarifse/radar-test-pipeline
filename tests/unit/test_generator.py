"""The commands of the signal generator, without a network."""
import pytest
from hypothesis import given, strategies as st

from lab.server import Generator


def test_values_can_be_set_and_read():
    g = Generator()
    assert g.line("ECHO2:RANG 123.5;ECHO2:RANG?") == "123.5"
    assert g.line(":echo2:range?") == "123.5"          # short, long, big and small letters
    assert g.line("ECHO1:STAT ON;ECHO1:STAT?;ECHO2:STAT?") == "1;0"


@pytest.mark.parametrize("command, code", [
    ("ECHO1:RANG 5000", -222), ("ECHO1:RANG nan", -222), ("ECHO1:RANG far", -104), ("ECHO9:RANG 5", -113), ("ECHO1:COLOUR 5", -113), ("OUTP MAYBE", -224), ("NONSENSE", -113),
])
def test_mistakes_are_reported_once(command, code):
    g = Generator()
    assert g.line(command) is None
    assert g.line("SYST:ERR?").startswith(f"{code},") and g.line("SYST:ERR?").startswith("0,")


def test_reset():
    g = Generator()
    g.line("ECHO1:RANG 20;ECHO1:STAT ON;OUTP ON;*RST")
    assert g.line("ECHO1:RANG?;ECHO1:STAT?;OUTP?") == "100;0;0"


@given(st.text(max_size=60))
def test_no_text_can_stop_the_generator(text):
    g = Generator()
    g.line(text)
    assert g.line("*OPC?") == "1"
