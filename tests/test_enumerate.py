"""The device enumeration retries a momentarily failing Apple service instead of
reporting "no device" at the first blip. Run: python -m unittest discover tests"""
import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("HOME", tempfile.mkdtemp())
for _name in ("pymobiledevice3", "pymobiledevice3.usbmux", "pymobiledevice3.ca", "pymobiledevice3.exceptions",
              "pymobiledevice3.lockdown", "pymobiledevice3.services", "pymobiledevice3.services.diagnostics",
              "pymobiledevice3.services.mobile_activation", "pymobiledevice3.services.mobile_config",
              "cryptography", "cryptography.x509", "cryptography.hazmat", "cryptography.hazmat.primitives",
              "cryptography.hazmat.primitives.serialization"):
    sys.modules.setdefault(_name, MagicMock())
for _exc in ("CloudConfigurationAlreadyPresentError", "MobileActivationException", "ProfileError"):
    if not isinstance(getattr(sys.modules["pymobiledevice3.exceptions"], _exc, None), type):
        setattr(sys.modules["pymobiledevice3.exceptions"], _exc, type(_exc, (Exception,), {}))

from iactivator import core  # noqa: E402


class Dev:
    def __init__(self, serial, connection_type="USB"):
        self.serial, self.connection_type = serial, connection_type


class FakeUsbmux:
    """list_devices() raises `fail_times` times, then returns `devices`."""
    def __init__(self, devices, fail_times=0):
        self.devices, self.fail_times, self.calls = devices, fail_times, 0

    async def list_devices(self):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise ConnectionError("usbmuxd rejected the connect request")
        return self.devices


class Enumerate(unittest.TestCase):
    def setUp(self):
        # Make _ensure_backend() a no-op: it returns early once every heavy global is set.
        self._saved = {k: getattr(core, k) for k in
                       ("usbmux", "create_using_usbmux", "create_keybag_file", "LockdownClient", "DiagnosticsService")}
        for k in ("create_using_usbmux", "create_keybag_file", "LockdownClient", "DiagnosticsService"):
            setattr(core, k, MagicMock())

        def restore():
            for k, v in self._saved.items():
                setattr(core, k, v)
        self.addCleanup(restore)

    def test_retries_then_succeeds(self):
        core.usbmux = FakeUsbmux([Dev("AAA"), Dev("BBB")], fail_times=2)
        got = asyncio.run(core._list_usb_devices(attempts=4, delay=0))
        self.assertEqual([d.serial for d in got], ["AAA", "BBB"])
        self.assertEqual(core.usbmux.calls, 3)  # failed twice, succeeded on the third

    def test_only_usb_devices_are_kept(self):
        core.usbmux = FakeUsbmux([Dev("AAA", "USB"), Dev("NET", "Network")])
        got = asyncio.run(core._list_usb_devices(attempts=2, delay=0))
        self.assertEqual([d.serial for d in got], ["AAA"])

    def test_empty_is_returned_immediately(self):
        core.usbmux = FakeUsbmux([])  # no phone plugged in
        got = asyncio.run(core._list_usb_devices(attempts=4, delay=0))
        self.assertEqual(got, [])
        self.assertEqual(core.usbmux.calls, 1)  # no retrying when the call simply returns nothing

    def test_raises_after_exhausting_attempts(self):
        core.usbmux = FakeUsbmux([Dev("AAA")], fail_times=99)
        with self.assertRaises(ConnectionError):
            asyncio.run(core._list_usb_devices(attempts=3, delay=0))
        self.assertEqual(core.usbmux.calls, 3)


if __name__ == "__main__":
    unittest.main()
