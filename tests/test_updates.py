from __future__ import annotations

import io
import json
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

from typing_context.updates import latest_release, start_windows_installer, version_number


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class UpdateTests(unittest.TestCase):
    def test_versions_are_compared_numerically(self):
        self.assertGreater(version_number("0.10.0"), version_number("v0.9.9"))
        with self.assertRaises(ValueError):
            version_number("development")

    @patch("typing_context.updates.urlopen")
    def test_latest_release_finds_matching_installer(self, mock_urlopen):
        mock_urlopen.return_value = FakeResponse(json.dumps({
            "tag_name": "v1.2.3", "html_url": "https://github.com/ddambiev/typing-context/releases/tag/v1.2.3",
            "body": "Notes", "assets": [{"name": "TypingContext-Setup-1.2.3.exe", "browser_download_url": "https://github.com/ddambiev/typing-context/releases/download/v1.2.3/TypingContext-Setup-1.2.3.exe"}],
        }).encode())
        release = latest_release()
        self.assertEqual(release.version, "1.2.3")
        self.assertTrue(release.installer_url.endswith("TypingContext-Setup-1.2.3.exe"))

    @patch("typing_context.updates.urlopen")
    def test_web_page_fallback_when_api_times_out(self, mock_urlopen):
        response = FakeResponse(b"release")
        response.geturl = lambda: "https://github.com/ddambiev/typing-context/releases/tag/v1.2.3"
        mock_urlopen.side_effect = [URLError(TimeoutError("timeout")), response]
        release = latest_release()
        self.assertEqual(release.version, "1.2.3")
        self.assertIn("TypingContext-Setup-1.2.3.exe", release.installer_url)

    @patch("typing_context.updates.urlopen")
    def test_release_without_installer_is_reported(self, mock_urlopen):
        mock_urlopen.return_value = FakeResponse(json.dumps({
            "tag_name": "v1.2.3", "html_url": "https://example.invalid", "assets": [],
        }).encode())
        self.assertEqual(latest_release().installer_url, "")

    @patch("typing_context.updates.os.getpid", return_value=4321)
    @patch("typing_context.updates.subprocess.Popen")
    def test_installer_waits_for_application_to_exit(self, mock_popen, _mock_getpid):
        start_windows_installer(Path("dist/TypingContext-Setup-1.2.3.exe"))
        arguments = mock_popen.call_args.args[0]
        command = arguments[-1]
        self.assertIn("Wait-Process -Id 4321 -Timeout 60", command)
        self.assertIn("TypingContext-Setup-1.2.3.exe", command)
        self.assertIn("'/SILENT'", command)
        self.assertTrue(mock_popen.call_args.kwargs["close_fds"])


if __name__ == "__main__":
    unittest.main()
