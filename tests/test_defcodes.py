import unittest

from dossier import defcodes


class Lookup(unittest.TestCase):
    def test_city_and_operator(self):
        info = defcodes.lookup("79161234567")
        self.assertEqual(info["operator"], "МТС")
        self.assertEqual(info["city"], "Москва")

    def test_free_number(self):
        self.assertEqual(defcodes.lookup("78001234567")["kind"], "free")

    def test_unknown_block(self):
        self.assertEqual(defcodes.lookup("77001234567")["kind"], "unknown")

    def test_wrong_length(self):
        self.assertEqual(defcodes.lookup("9161234567"), {})


if __name__ == "__main__":
    unittest.main()
