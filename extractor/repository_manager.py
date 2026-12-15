
import hashlib
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import urlparse


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_WORKSPACE = PROJECT_ROOT / "workspace"

OWNER_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{1,39}$")
REPOSITORY_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")


class RepositoryManagerError(Exception):
    """Base exception for repository management errors."""


class InvalidRepositoryURLError(RepositoryManagerError):
    """Raised when a URL is not a supported public GitHub URL."""


class RepositoryCloneError(RepositoryManagerError):
    """Raised when Git cannot clone a repository."""


class RepositoryManager:

    def __init__(self, workspace_dir=None, clone_timeout=300):
        self.workspace_dir = Path(
            workspace_dir or DEFAULT_WORKSPACE
        ).resolve()

        self.clone_timeout = clone_timeout

    @staticmethod
    def parse_github_url(url):
        """Validate and normalize a public GitHub HTTPS URL."""

        if not isinstance(url, str) or not url.strip():
            raise InvalidRepositoryURLError(
                "Enter a GitHub repository URL."
            )

        parsed = urlparse(url.strip())

        if parsed.scheme.lower() != "https":
            raise InvalidRepositoryURLError(
                "Only HTTPS GitHub URLs are supported."
            )

        if parsed.hostname != "github.com":
            raise InvalidRepositoryURLError(
                "Only github.com repository URLs are supported."
            )

        if parsed.port is not None:
            raise InvalidRepositoryURLError(
                "Custom URL ports are not supported."
            )

        if parsed.username or parsed.password:
            raise InvalidRepositoryURLError(
                "URLs containing credentials are not allowed."
            )

        if parsed.query or parsed.fragment:
            raise InvalidRepositoryURLError(
                "URL query parameters and fragments are not supported."
            )

        path = parsed.path.strip("/")

        if path.endswith(".git"):
            path = path[:-4]

        parts = path.split("/")

        if len(parts) != 2:
            raise InvalidRepositoryURLError(
                "Use the format https://github.com/owner/repository"
            )

        owner, repository = parts

        if (
            not OWNER_PATTERN.fullmatch(owner)
            or owner in {".", ".."}
        ):
            raise InvalidRepositoryURLError(
                "The GitHub owner name is invalid."
            )

        if (
            not REPOSITORY_PATTERN.fullmatch(repository)
            or repository in {".", ".."}
        ):
            raise InvalidRepositoryURLError(
                "The repository name is invalid."
            )

        normalized_url = (
            f"https://github.com/{owner}/{repository}.git"
        )

        return {
            "owner": owner,
            "repository": repository,
            "clone_url": normalized_url,
        }

    def clone_public_repository(self, url):
        """Clone a public GitHub repository into an isolated workspace."""

        details = self.parse_github_url(url)

        owner = details["owner"]
        repository = details["repository"]

        identity = f"{owner.lower()}/{repository.lower()}"

        repository_id = hashlib.sha256(
            identity.encode("utf-8")
        ).hexdigest()[:12]

        self.workspace_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        destination = self.workspace_dir / (
            f"{owner}__{repository}__{repository_id}"
        )

        if destination.exists():
            raise RepositoryManagerError(
                "This repository already has a workspace. "
                "Use its existing workspace or remove it before cloning again."
            )

        command = [
            "git",
            "-c",
            "credential.helper=",
            "clone",
            "--depth",
            "1",
            "--no-tags",
            details["clone_url"],
            str(destination),
        ]

        environment = os.environ.copy()
        environment["GIT_TERMINAL_PROMPT"] = "0"
        environment["GCM_INTERACTIVE"] = "Never"

        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.clone_timeout,
                check=False,
                env=environment,
            )

        except FileNotFoundError as error:
            raise RepositoryCloneError(
                "Git was not found. Install Git and try again."
            ) from error

        except subprocess.TimeoutExpired as error:
            self._remove_workspace(destination)

            raise RepositoryCloneError(
                "Repository cloning timed out."
            ) from error

        except OSError as error:
            self._remove_workspace(destination)

            raise RepositoryCloneError(
                f"Could not start Git: {error}"
            ) from error

        if result.returncode != 0:
            self._remove_workspace(destination)

            message = result.stderr.strip() or (
                "Git could not clone the repository."
            )

            raise RepositoryCloneError(message[-2000:])

        try:
            commit_result = subprocess.run(
                [
                    "git",
                    "-C",
                    str(destination),
                    "rev-parse",
                    "HEAD",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
                check=True,
            )

            commit_sha = commit_result.stdout.strip()

        except (OSError, subprocess.SubprocessError) as error:
            self._remove_workspace(destination)

            raise RepositoryCloneError(
                "Repository was cloned, but its commit could not be identified."
            ) from error

        return {
            "repository_id": repository_id,
            "owner": owner,
            "repository": repository,
            "clone_url": details["clone_url"],
            "local_path": str(destination),
            "commit_sha": commit_sha,
        }

    @staticmethod
    def _remove_workspace(path):
        """Remove an incomplete clone without affecting other repositories."""

        if path.exists():
            import shutil
            shutil.rmtree(path, ignore_errors=True)
