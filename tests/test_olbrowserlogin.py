import tempfile
import unittest
from unittest.mock import Mock

from olsync.olbrowserlogin import browser_exit_error, domain_matches, is_project_url


class BrowserLoginHelpersTests(unittest.TestCase):
    def test_accepts_dashboard_and_editor_urls(self):
        base_url = "https://www.overleaf.com"

        self.assertTrue(is_project_url("https://www.overleaf.com/project", base_url))
        self.assertTrue(
            is_project_url("https://www.overleaf.com/project/abc", base_url)
        )
        self.assertFalse(is_project_url("https://www.overleaf.com/login", base_url))
        self.assertFalse(is_project_url("https://example.com/project", base_url))

    def test_cookie_domain_must_belong_to_overleaf_host(self):
        self.assertTrue(domain_matches("www.overleaf.com", ".overleaf.com"))
        self.assertTrue(domain_matches("www.overleaf.com", "www.overleaf.com"))
        self.assertFalse(domain_matches("www.overleaf.com", ".example.com"))

    def test_browser_exit_error_includes_stderr(self):
        process = Mock(returncode=1)
        with tempfile.TemporaryFile() as stderr_file:
            stderr_file.write(b"Missing X server or $DISPLAY")
            error = browser_exit_error(process, stderr_file)

        self.assertIn("status 1", str(error))
        self.assertIn("Missing X server", str(error))


if __name__ == "__main__":
    unittest.main()
