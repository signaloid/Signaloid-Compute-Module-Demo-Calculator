#   Copyright (c) 2026, Signaloid.
#
#   Permission is hereby granted, free of charge, to any person obtaining a
#   copy of this software and associated documentation files (the "Software"),
#   to deal in the Software without restriction, including without limitation
#   the rights to use, copy, modify, merge, publish, distribute, sublicense,
#   and/or sell copies of the Software, and to permit persons to whom the
#   Software is furnished to do so, subject to the following conditions:
#
#   The above copyright notice and this permission notice shall be included in
#   all copies or substantial portions of the Software.
#
#   THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
#   IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
#   FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
#   AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
#   LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
#   FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
#   DEALINGS IN THE SOFTWARE.


"""
Tests of the benchmarking helpers in app_helpers.py. They need no compute
module. Run with `python3 -m pytest` or `python3 test_benchmark_helpers.py`
in this directory, with the host application's requirements installed.
"""


import json
import os
import tempfile

import app_helpers


class FakeModule:
    """
    Stands in for a C0-microSD+ or C0-SD: Done a few polls after a command,
    WaitingForCommand once the command is cleared, or InvalidCommand. With
    ``trap``, the core traps while calculating and STATUS stays Calculating;
    with ``ignore``, the device never starts the command.
    """

    NO_TRAP = (0xFFFFFFFF, 0, 0)

    def __init__(
        self,
        invalid: bool = False,
        trap: bool = False,
        ignore: bool = False,
    ):
        self.command = 0
        self.polls = 0
        self.invalid = invalid
        self.trap = trap
        self.ignore = ignore
        self.writes: list[int] = []

    def set_command(self, value: int) -> None:
        self.command = value
        self.writes.append(value)
        self.polls = 0

    def get_status(self) -> int:
        self.polls += 1
        if self.command == 0 or self.ignore:
            return app_helpers.C0Status.WaitingForCommand
        if self.invalid:
            return app_helpers.C0Status.InvalidCommand
        if self.polls > 3 and not self.trap:
            return app_helpers.C0Status.Done
        return app_helpers.C0Status.Calculating

    def soc_is_running(self) -> bool:
        return True

    def get_trap_status(self) -> tuple[int, int, int]:
        if self.trap and self.polls > 2:
            return (2, 0x1000, 0)
        return self.NO_TRAP


def test_encode_command_register():
    assert app_helpers.encode_command_register(1, 1) == 0x00000001
    assert app_helpers.encode_command_register(5, 20) == 0x00130005
    assert app_helpers.encode_command_register(1, 65536) == 0xFFFF0001


def test_iteration_count_bounds():
    assert app_helpers.iteration_count("65536") == 65536
    for value in ("0", "65537"):
        try:
            app_helpers.iteration_count(value)
        except Exception as error:
            assert "between 1 and 65536" in str(error)
        else:
            raise AssertionError(f"accepted {value}")


def test_run_and_measure_device():
    module = FakeModule()
    seconds = app_helpers.run_and_measure_device(module, 0x00130005)
    assert seconds > 0
    assert module.writes == [0x00130005, 0]


def test_run_and_measure_device_invalid_command():
    module = FakeModule(invalid=True)
    try:
        app_helpers.run_and_measure_device(module, 7)
    except app_helpers.InvalidCommandError:
        assert module.writes == [7, 0]
    else:
        raise AssertionError("no InvalidCommandError")


def test_run_and_measure_device_trap():
    module = FakeModule(trap=True)
    interval = app_helpers.CORE_CHECK_INTERVAL
    app_helpers.CORE_CHECK_INTERVAL = 0.0
    try:
        app_helpers.run_and_measure_device(module, 7)
    except app_helpers.CoreStopped as error:
        assert error.mcause == 2
        assert module.writes == [7, 0]
    else:
        raise AssertionError("no CoreStopped")
    finally:
        app_helpers.CORE_CHECK_INTERVAL = interval


def test_run_and_measure_device_start_timeout():
    module = FakeModule(ignore=True)
    try:
        app_helpers.run_and_measure_device(module, 7, timeout=0.01)
    except TimeoutError:
        assert module.writes == [7, 0]
    else:
        raise AssertionError("no TimeoutError")


def test_write_benchmark_json():
    with tempfile.TemporaryDirectory() as directory:
        path = os.path.join(directory, "benchmark.json")
        app_helpers.write_benchmark_json(path, "add", 100, 0.25)
        with open(path) as file:
            record = json.load(file)
    assert record["command"] == "add"
    assert record["iterations"] == 100
    assert record["seconds"] == 0.25
    assert record["timestamp"].endswith("+00:00")


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
    print("All tests passed.")
