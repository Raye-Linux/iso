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


if __name__ == "__main__":
    unittest.main()
