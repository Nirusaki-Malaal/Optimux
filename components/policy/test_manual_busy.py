import fcntl
from pathlib import Path
import tempfile
import unittest
from adapters.niri import manual_switch_busy


class ManualBusyTests(unittest.TestCase):
    def test_missing_or_unlocked_guard_is_not_busy(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertFalse(manual_switch_busy(root))
            (root/'dmux-manual-switch.lock').touch()
            self.assertFalse(manual_switch_busy(root))

    def test_existing_actor_is_detected_and_query_does_not_steal_lock(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with (root/'dmux-manual-switch.lock').open('a') as actor:
                fcntl.flock(actor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                self.assertTrue(manual_switch_busy(root))
                self.assertTrue(manual_switch_busy(root))
            self.assertFalse(manual_switch_busy(root))


if __name__ == '__main__':
    unittest.main()
