import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'remote-script', 'ClaudeBridge'))

import unittest
from unittest.mock import MagicMock
from lom_resolver import resolve, set_value, serialize, schema

class TestResolve(unittest.TestCase):
    def test_simple_property(self):
        root = MagicMock()
        root.tempo = 120.0
        result = resolve(root, "tempo")
        self.assertEqual(result, 120.0)

    def test_nested_property(self):
        root = MagicMock()
        root.tracks = MagicMock()
        root.tracks.__getitem__ = MagicMock(return_value=MagicMock(name="Guitar"))
        track = MagicMock()
        track.name = "Guitar"
        root.tracks.__getitem__.return_value = track
        result = resolve(root, "tracks[0].name")
        self.assertEqual(result, "Guitar")

    def test_invalid_path_raises(self):
        root = MagicMock(spec=[])  # no attributes
        with self.assertRaises(AttributeError):
            resolve(root, "nonexistent")

    def test_index_out_of_range_raises(self):
        root = MagicMock()
        root.tracks = []
        with self.assertRaises(IndexError):
            resolve(root, "tracks[0]")

class TestSetValue(unittest.TestCase):
    def test_set_simple(self):
        root = MagicMock()
        param = MagicMock()
        root.tracks = [MagicMock(devices=[MagicMock(parameters=[param])])]
        set_value(root, "tracks[0].devices[0].parameters[0].value", 0.75)
        self.assertEqual(param.value, 0.75)

class TestSerialize(unittest.TestCase):
    def test_scalar_passthrough(self):
        self.assertEqual(serialize(42), 42)
        self.assertEqual(serialize("hello"), "hello")
        self.assertEqual(serialize(3.14), 3.14)
        self.assertEqual(serialize(True), True)
        self.assertIsNone(serialize(None))

    def test_list_serialized(self):
        result = serialize([1, 2, 3])
        self.assertEqual(result, [1, 2, 3])

class TestSchema(unittest.TestCase):
    def test_returns_property_names(self):
        class Track:
            def __init__(self):
                self.name = "Guitar"
                self.volume = 0.5

        obj = Track()
        result = schema(obj)
        self.assertIn("properties", result)
        self.assertIn("type", result)
        self.assertEqual(result["type"], "Track")
        prop_names = [p["name"] for p in result["properties"]]
        self.assertIn("name", prop_names)
        # schema() reports only a fixed whitelist of known-safe properties,
        # so an arbitrary attribute such as "volume" is not listed.
        self.assertNotIn("volume", prop_names)

if __name__ == "__main__":
    unittest.main()
