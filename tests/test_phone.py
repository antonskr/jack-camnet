import unittest

from dossier import phone


class Normalize(unittest.TestCase):
    def test_formats(self):
        for raw in ("89161234567", "+7 916 123-45-67", "8 (916) 123 45 67",
                    "7-916-1234567", "9161234567"):
            self.assertEqual(phone.normalize(raw), "79161234567", raw)

    def test_foreign_and_short(self):
        for raw in ("380501112233", "12345", "", "91612345"):
            with self.assertRaises(phone.PhoneError):
                phone.normalize(raw)

    def test_pretty(self):
        self.assertEqual(phone.pretty("79161234567"), "+7 916 123-45-67")
        self.assertEqual(phone.mask("79161234567"), "+7 916 ***-**-67")


if __name__ == "__main__":
    unittest.main()
