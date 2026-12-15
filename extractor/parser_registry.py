
from extractor.adapters import ALL_ADAPTERS
from extractor.language_detector import LanguageDetector


class ParserRegistry:

    def __init__(self, adapters=None):
        self.detector = LanguageDetector()
        self.adapters = {}

        adapter_classes = adapters if adapters is not None else ALL_ADAPTERS

        for adapter_class in adapter_classes:
            adapter = adapter_class() if isinstance(adapter_class, type) else adapter_class
            self.register(adapter)

    def register(self, adapter):
        language = adapter.language_name

        if language in self.adapters:
            raise ValueError(
                f"Adapter already registered: {language}"
            )

        self.adapters[language] = adapter

    def get_adapter(self, language):
        return self.adapters.get(language)

    def get_adapter_for_file(self, file_path):
        language = self.detector.detect_file(file_path)
        return self.get_adapter(language) if language else None

    def group_repository_files(self, repository):
        detection = self.detector.detect_repository(repository)

        groups = {}

        for language, files in detection["files_by_language"].items():
            adapter = self.get_adapter(language)

            if adapter is None:
                continue

            groups[language] = [
                path for path in files
                if adapter.supports_file(path)
            ]

        return {
            **detection,
            "files_by_language": groups,
            "registered_languages": sorted(self.adapters),
            "unregistered_languages": sorted(
                set(detection["languages"]) - set(self.adapters)
            ),
        }
