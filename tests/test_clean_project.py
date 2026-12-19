import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import clean_project


class CleanProjectTests(unittest.TestCase):
    def test_removes_caches_but_preserves_sources_and_recorded_data(self):
        with tempfile.TemporaryDirectory() as root:
            cache = os.path.join(root, "__pycache__")
            logs = os.path.join(root, "A1", "logs")
            os.makedirs(cache)
            os.makedirs(logs)
            for path in (
                os.path.join(cache, "app.pyc"),
                os.path.join(root, "app.py"),
                os.path.join(logs, "run.csv"),
            ):
                with open(path, "w", encoding="utf-8") as file:
                    file.write("data")

            dirs, files, errors = clean_project.clean_project(root, dry_run=True)
            self.assertEqual((dirs, files, errors), (1, 0, 0))
            self.assertTrue(os.path.exists(os.path.join(cache, "app.pyc")))

            dirs, files, errors = clean_project.clean_project(root)
            self.assertEqual((dirs, files, errors), (1, 0, 0))
            self.assertFalse(os.path.exists(cache))
            self.assertTrue(os.path.isfile(os.path.join(root, "app.py")))
            self.assertTrue(os.path.isfile(os.path.join(logs, "run.csv")))

    def test_logs_and_generated_images_require_explicit_options(self):
        with tempfile.TemporaryDirectory() as root:
            logs = os.path.join(root, "logs")
            os.makedirs(logs)
            log_file = os.path.join(logs, "run.csv")
            image = os.path.join(root, "c3_result.png")
            for path in (log_file, image):
                with open(path, "w", encoding="utf-8") as file:
                    file.write("data")

            clean_project.clean_project(root)
            self.assertTrue(os.path.isfile(log_file))
            self.assertTrue(os.path.isfile(image))

            dirs, files, errors = clean_project.clean_project(
                root, delete_logs=True, generated=True
            )
            self.assertEqual((dirs, files, errors), (1, 1, 0))
            self.assertFalse(os.path.exists(logs))
            self.assertFalse(os.path.exists(image))


if __name__ == "__main__":
    unittest.main()
