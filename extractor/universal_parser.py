
from datetime import datetime, timezone
from pathlib import Path

from extractor.cross_file_resolver import CrossFileResolver
from extractor.graph_builder import UniversalGraphBuilder
from extractor.parser_registry import ParserRegistry


class UniversalGraphExtractor:

    def __init__(self, registry=None):
        self.registry = registry or ParserRegistry()
        self.cross_file_resolver = CrossFileResolver()

    def extract(self, repository, metadata=None):
        root = Path(repository).resolve()

        if not root.is_dir():
            raise NotADirectoryError(
                f"Repository does not exist: {root}"
            )

        detection = self.registry.group_repository_files(root)

        builder = UniversalGraphBuilder()
        parsed_files = []
        extracted_languages = set()
        diagnostics = []

        # Pass 1: Parse files and create module nodes.
        for language, files in detection["files_by_language"].items():
            adapter = self.registry.get_adapter(language)

            if adapter is None:
                continue

            for path in files:
                try:
                    parsed = adapter.parse_file(path)
                    parsed["relative_path"] = str(
                        path.relative_to(root)
                    ).replace("\\", "/")

                    builder.build_module(path, root, language)
                    parsed_files.append((adapter, parsed))
                    extracted_languages.add(language)

                    if parsed["has_errors"]:
                        diagnostics.append({
                            "file": parsed["relative_path"],
                            "language": language,
                            "type": "syntax_error",
                            "message": (
                                "Tree-sitter reported syntax errors. "
                                "Partial extraction may be incomplete."
                            ),
                        })

                except (OSError, UnicodeError, ValueError) as error:
                    diagnostics.append({
                        "file": str(path.relative_to(root)),
                        "language": language,
                        "type": "parse_error",
                        "message": str(error),
                    })

        # Pass 2: Extract and index symbols.
        for adapter, parsed in parsed_files:
            try:
                symbols = adapter.extract_symbols(parsed)
                builder.index_symbols(parsed["path"], symbols)

            except Exception as error:
                diagnostics.append({
                    "file": parsed["relative_path"],
                    "language": adapter.language_name,
                    "type": "symbol_extraction_error",
                    "message": str(error),
                })

        # Pass 3: Build structural containment.
        builder.add_containment_edges()

        # Build repository-wide index.
        repository_index = builder.build_repository_index()

        # Pass 4: Extract adapter-specific relationships.
        for adapter, parsed in parsed_files:
            try:
                absolute_path = str(parsed["path"].resolve())

                symbols = list({
                    symbol.id: symbol
                    for symbol in repository_index["symbols_by_file"][
                        absolute_path
                    ].values()
                }.values())

                relationships = adapter.extract_relationships(
                    parsed,
                    symbols,
                    repository_index,
                )

                builder.add_relationships(relationships)

            except Exception as error:
                diagnostics.append({
                    "file": parsed["relative_path"],
                    "language": adapter.language_name,
                    "type": "relationship_extraction_error",
                    "message": str(error),
                })

        # Pass 5: Resolve supported cross-file relationships.
        try:
            cross_file_edges = self.cross_file_resolver.resolve(
                parsed_files,
                repository_index,
            )
            builder.add_relationships(cross_file_edges)

        except Exception as error:
            diagnostics.append({
                "file": None,
                "language": "multiple",
                "type": "cross_file_resolution_error",
                "message": str(error),
            })

        extra_metadata = {
            "extracted_at": datetime.now(
                timezone.utc
            ).isoformat(),
            "supported_files": detection[
                "total_supported_files"
            ],
            "extracted_languages": sorted(extracted_languages),
            "unsupported_languages": detection[
                "unregistered_languages"
            ],
            "diagnostics": diagnostics,
        }

        if metadata:
            extra_metadata.update(metadata)

        return builder.finalize(
            repository_name=root.name,
            languages=extracted_languages,
            metadata=extra_metadata,
        )
