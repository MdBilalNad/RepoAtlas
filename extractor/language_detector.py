
from collections import Counter
from pathlib import Path


EXTENSION_MAP = {
    ".py": "python",

    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",

    ".ts": "typescript",
    ".tsx": "typescript",

    ".java": "java",

    ".c": "c",

    ".cc": "cpp",
    ".cpp": "cpp",
    ".cxx": "cpp",
    ".hpp": "cpp",
    ".hh": "cpp",
    ".hxx": "cpp",

    ".go": "go",

    ".rs": "rust",
}


EXCLUDED_DIRECTORIES = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    "vendor",
    "build",
    "dist",
    "target",
}


class LanguageDetector:

    def detect_file(self, file_path):
        extension = Path(file_path).suffix.lower()

        return EXTENSION_MAP.get(extension)

    def detect_repository(self, repository):
        root = Path(repository).resolve()

        if not root.is_dir():
            raise NotADirectoryError(
                f"Repository directory does not exist: {root}"
            )

        files_by_language = {}
        unsupported_files = []
        ambiguous_files = []
        counts = Counter()

        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue

            relative = path.relative_to(root)

            if any(
                part.lower() in EXCLUDED_DIRECTORIES
                for part in relative.parts
            ):
                continue

            language = self.detect_file(path)

            if language is None:
                if path.suffix.lower() == ".h":
                    ambiguous_files.append(str(relative))
                else:
                    unsupported_files.append(str(relative))

                continue

            files_by_language.setdefault(
                language, []
            ).append(path)

            counts[language] += 1

        return {
            "repository": str(root),
            "files_by_language": files_by_language,
            "language_counts": dict(counts),
            "total_supported_files": sum(counts.values()),
            "unsupported_files": unsupported_files,
            "ambiguous_files": ambiguous_files,
            "languages": sorted(files_by_language),
        }
