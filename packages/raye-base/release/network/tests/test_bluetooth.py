"""Programs that ask for Bluetooth without an adapter get their answer at once."""
from pathlib import Path
import unittest

NETWORK = Path(__file__).resolve().parents[1]


class Bluetooth(unittest.TestCase):
    def test_a_program_that_asks_without_an_adapter_gets_its_answer_at_once(self):
        # udev starts Bluetooth where there is an adapter, also one plugged in later
        lines = (NETWORK / "org.bluez.service").read_text().splitlines()
        self.assertIn("Name=org.bluez", lines)
        self.assertIn("Exec=/bin/false", lines)
        self.assertFalse([l for l in lines if l.startswith("SystemdService=")])
        paths = (NETWORK.parents[1] / "debian" / "raye-release-paths").read_text()
        self.assertRegex(paths, r"(?m)^raye-system +release/network/org\.bluez\.service "
                                r"+usr/share/dbus-1/system-services/org\.bluez\.service +divert$")


if __name__ == "__main__":
    unittest.main()
