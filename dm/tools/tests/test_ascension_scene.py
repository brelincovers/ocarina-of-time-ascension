"""Exercise the size invariant without shipping any title data."""
from pathlib import Path
import sys
import unittest
from struct import pack

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ascension_scene import extend_distances


def sample(key):
    names = key + b'\0LodSetting\0'
    table = pack('<4I', 0x2c2, 16, 17 + len(key), 16 + len(names)) + names
    table += bytes(-len(table) % 4)
    root = 16 + len(table)
    return (pack('<4I', 0x74259, 16, 0, root) + table +
            pack('<5If', 0x1c1, 0xc1000001, root + 12, 0x1c1, 0xd2000000, 40))


class TestFoliage(unittest.TestCase):
    def test_missing_distance_is_untouched(self):
        b = sample(b'Other')
        self.assertEqual(extend_distances(b), b)

    def test_existing_float_only(self):
        b = sample(b'Dist_LowTree')
        self.assertEqual(extend_distances(b), b[:-4] + pack('<f', 50))


if __name__ == '__main__':
    unittest.main()
