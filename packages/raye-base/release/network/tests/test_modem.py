"""ModemManager runs only where a modem can be, and starts when one comes."""
from pathlib import Path
import re
import unittest

NETWORK = Path(__file__).resolve().parents[1]


class Modem(unittest.TestCase):
    def test_every_device_that_allows_the_service_also_starts_it(self):
        conf = (NETWORK / "ModemManager.service.d/raye-with-modem.conf").read_text()
        rule = (NETWORK / "72-raye-modem.rules").read_text()
        allowed = re.findall(r"^ConditionPathExistsGlob=\|/dev/(\S+)$", conf, re.M)
        self.assertEqual(len(allowed), conf.count("\nCondition"), "each is an alternative (|)")
        self.assertEqual(sorted(allowed), sorted(re.search(r'KERNEL=="([^"]+)"', rule)[1].split("|")))
        self.assertIn("ModemManager.service", rule)

    def test_a_program_that_asks_without_a_modem_gets_its_answer_at_once(self):
        # with SystemdService= the bus waits 25 s for a service systemd skipped
        lines = (NETWORK / "org.freedesktop.ModemManager1.service").read_text().splitlines()
        self.assertIn("Name=org.freedesktop.ModemManager1", lines)
        self.assertIn("Exec=/bin/false", lines)
        self.assertFalse([l for l in lines if l.startswith("SystemdService=")])
        paths = (NETWORK.parents[1] / "debian" / "raye-release-paths").read_text()
        self.assertRegex(paths, r"(?m)^raye-system +release/network/org\.freedesktop\.ModemManager1\.service "
                                r"+usr/share/dbus-1/system-services/org\.freedesktop\.ModemManager1\.service +divert$")

    def test_the_same_for_bluetooth(self):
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
