
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

from extractor.repository_manager import (
    RepositoryManager,
    InvalidRepositoryURLError,
    RepositoryManagerError,
)


class TestRepositoryURLValidation(unittest.TestCase):

    def test_valid_github_url(self):
        result = RepositoryManager.parse_github_url(
            "https://github.com/example/project"
        )

        self.assertEqual(result["owner"], "example")
        self.assertEqual(result["repository"], "project")

    def test_valid_git_suffix(self):
        result = RepositoryManager.parse_github_url(
            "https://github.com/example/project.git"
        )

        self.assertEqual(
            result["clone_url"],
            "https://github.com/example/project.git",
        )

    def test_trailing_slash(self):
        result = RepositoryManager.parse_github_url(
            "https://github.com/example/project/"
        )

        self.assertEqual(result["repository"], "project")

    def test_reject_non_github_domain(self):
        with self.assertRaises(InvalidRepositoryURLError):
            RepositoryManager.parse_github_url(
                "https://example.com/user/project"
            )

    def test_reject_http(self):
        with self.assertRaises(InvalidRepositoryURLError):
            RepositoryManager.parse_github_url(
                "http://github.com/user/project"
            )

    def test_reject_ssh(self):
        with self.assertRaises(InvalidRepositoryURLError):
            RepositoryManager.parse_github_url(
                "git@github.com:user/project.git"
            )

    def test_reject_missing_repository(self):
        with self.assertRaises(InvalidRepositoryURLError):
            RepositoryManager.parse_github_url(
                "https://github.com/user"
            )

    def test_reject_extra_path(self):
        with self.assertRaises(InvalidRepositoryURLError):
            RepositoryManager.parse_github_url(
                "https://github.com/user/project/tree/main"
            )

    def test_reject_credentials(self):
        with self.assertRaises(InvalidRepositoryURLError):
            RepositoryManager.parse_github_url(
                "https://user:password@github.com/user/project"
            )

    def test_reject_query_parameters(self):
        with self.assertRaises(InvalidRepositoryURLError):
            RepositoryManager.parse_github_url(
                "https://github.com/user/project?token=abc"
            )

    def test_reject_empty_url(self):
        with self.assertRaises(InvalidRepositoryURLError):
            RepositoryManager.parse_github_url("")


class TestRepositoryCloning(unittest.TestCase):

    @patch("extractor.repository_manager.subprocess.run")
    def test_successful_clone(self, mock_run):

        mock_run.side_effect = [
            Mock(returncode=0, stdout="", stderr=""),
            Mock(
                returncode=0,
                stdout="abc123commit\n",
                stderr="",
            ),
        ]

        with tempfile.TemporaryDirectory() as temporary:
            manager = RepositoryManager(
                workspace_dir=Path(temporary)
            )

            result = manager.clone_public_repository(
                "https://github.com/example/project"
            )

            self.assertEqual(result["owner"], "example")
            self.assertEqual(result["repository"], "project")
            self.assertEqual(result["commit_sha"], "abc123commit")
            self.assertTrue(
                result["local_path"].startswith(temporary)
            )

            self.assertEqual(mock_run.call_count, 2)

    @patch("extractor.repository_manager.subprocess.run")
    def test_failed_clone_raises_error(self, mock_run):

        mock_run.return_value = Mock(
            returncode=128,
            stdout="",
            stderr="Repository not found.",
        )

        with tempfile.TemporaryDirectory() as temporary:
            manager = RepositoryManager(
                workspace_dir=Path(temporary)
            )

            with self.assertRaises(RepositoryManagerError):
                manager.clone_public_repository(
                    "https://github.com/example/project"
                )

    @patch("extractor.repository_manager.subprocess.run")
    def test_existing_workspace_is_not_overwritten(self, mock_run):

        with tempfile.TemporaryDirectory() as temporary:
            manager = RepositoryManager(
                workspace_dir=Path(temporary)
            )

            details = manager.parse_github_url(
                "https://github.com/example/project"
            )

            identity = "example/project"
            import hashlib

            repository_id = hashlib.sha256(
                identity.encode("utf-8")
            ).hexdigest()[:12]

            existing = (
                Path(temporary)
                / f"example__project__{repository_id}"
            )

            existing.mkdir()

            with self.assertRaises(RepositoryManagerError):
                manager.clone_public_repository(
                    "https://github.com/example/project"
                )

            mock_run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
