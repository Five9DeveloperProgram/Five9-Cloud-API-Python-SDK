import tempfile
import unittest
from pathlib import Path

from scripts.utilities.import_ani_group_csv import find_group_by_name, parse_csv


class ParseAniGroupCsvTests(unittest.TestCase):
    def write_csv(self, content: str, filename: str = "LegacyGroup.csv") -> Path:
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        path = Path(temp_dir.name) / filename
        path.write_text(content)
        return path

    def test_parses_headered_multi_group_csv(self):
        path = self.write_csv(
            "ANI Group Name,ANI,AreaCode\n"
            "Group A,5555550101,555\n"
            "Group B,5555550102,555\n"
        )

        rows = parse_csv(path)

        self.assertEqual(
            rows,
            [
                {"group_name": "Group A", "ani": "+15555550101", "prefixes": ["+1555"]},
                {"group_name": "Group B", "ani": "+15555550102", "prefixes": ["+1555"]},
            ],
        )

    def test_preserves_legacy_filename_group_and_multiple_prefixes(self):
        path = self.write_csv('NJ,5555550101,"555,556"\n')

        rows = parse_csv(path)

        self.assertEqual(
            rows,
            [
                {
                    "group_name": "LegacyGroup",
                    "ani": "+15555550101",
                    "prefixes": ["+1555", "+1556"],
                }
            ],
        )

    def test_rejects_invalid_mapping(self):
        path = self.write_csv(
            "ANI Group Name,ANI,AreaCode\n"
            "Group A,not-a-phone,555\n"
        )

        with self.assertRaisesRegex(ValueError, "line 2"):
            parse_csv(path)

    def test_finds_existing_group_case_insensitively(self):
        groups = [{"name": "Example group", "aniGroupId": "42"}]

        group = find_group_by_name(groups, "Example Group")

        self.assertIs(group, groups[0])


if __name__ == "__main__":
    unittest.main()