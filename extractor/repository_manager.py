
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

        if not OWNER_PATTERN.fullmatch(owner) or owner in {".", ".."}:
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

        return {
            "owner": owner,
            "repository": repository,
            "clone_url": (
                f"https://github.com/{owner}/{repository}.git"
            ),
        }

    @staticmethod
    def _normalize_remote(remote_url):
        remote_url = remote_url.strip()

        if remote_url.startswith("git@github.com:"):
            path = remote_url.split(":", 1)[1]
        else:
            parsed = urlparse(remote_url)

            if parsed.hostname not in {
                "github.com",
                "www.github.com",
            }:
                raise RepositoryManagerError(
                    "The existing workspace does not use a GitHub remote."
                )

            if parsed.username or parsed.password:
                raise RepositoryManagerError(
                    "The existing Git remote contains credentials."
                )

            path = parsed.path.strip("/")

        if path.endswith(".git"):
            path = path[:-4]

        parts = path.split("/")

        if len(parts) != 2:
            raise RepositoryManagerError(
                "The existing Git remote is not a valid GitHub repository URL."
            )

        owner, repository = parts

        return owner.casefold(), repository.casefold()

    def _git_command(self, destination, *arguments):
        try:
            result = subprocess.run(
                [
                    "git",
                    "-C",
                    str(destination),
                    *arguments,
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
                check=False,
            )

        except FileNotFoundError as error:
            raise RepositoryCloneError(
                "Git was not found. Install Git and try again."
            ) from error

        except (OSError, subprocess.SubprocessError) as error:
            raise RepositoryManagerError(
                f"Could not inspect the existing workspace: {error}"
            ) from error

        if result.returncode != 0:
            message = result.stderr.strip() or result.stdout.strip()

            raise RepositoryManagerError(
                message or "Could not inspect the existing Git repository."
            )

        return result.stdout.strip()

    def _reuse_existing_workspace(
        self,
        destination,
        owner,
        repository,
        details,
        repository_id,
    ):
        if not destination.is_dir():
            raise RepositoryManagerError(
                "The repository workspace path exists but is not a directory."
            )

        # Avoid invoking Git for an ordinary existing directory.
        git_metadata = destination / ".git"

        if not git_metadata.exists():
            raise RepositoryManagerError(
                "A workspace already exists at this location, "
                "but it is not a valid Git repository. It was not modified."
            )

        is_git = self._git_command(
            destination,
            "rev-parse",
            "--is-inside-work-tree",
        )

        if is_git.lower() != "true":
            raise RepositoryManagerError(
                "The existing workspace is not a valid Git repository."
            )

        remote_url = self._git_command(
            destination,
            "remote",
            "get-url",
            "origin",
        )

        existing_identity = self._normalize_remote(remote_url)

        requested_identity = (
            owner.casefold(),
            repository.casefold(),
        )

        if existing_identity != requested_identity:
            raise RepositoryManagerError(
                "The existing workspace belongs to a different GitHub repository. "
                "It was not modified."
            )

        commit_sha = self._git_command(
            destination,
            "rev-parse",
            "HEAD",
        )

        return {
            "repository_id": repository_id,
            "owner": owner,
            "repository": repository,
            "clone_url": details["clone_url"],
            "local_path": str(destination),
            "commit_sha": commit_sha,
            "reused_workspace": True,
        }

    def clone_public_repository(self, url):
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
            return self._reuse_existing_workspace(
                destination=destination,
                owner=owner,
                repository=repository,
                details=details,
                repository_id=repository_id,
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
            "reused_workspace": False,
        }

    @staticmethod
    def _remove_workspace(path):
        if path.exists():
            import shutil
            shutil.rmtree(path, ignore_errors=True)
