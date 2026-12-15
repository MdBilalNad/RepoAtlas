
from abc import ABC, abstractmethod
from pathlib import Path

from tree_sitter import Language, Parser


class BaseLanguageAdapter(ABC):
    """
    Common interface for all RepoAtlas language adapters.

    Each adapter parses source files and exposes language-specific
    extraction logic through a consistent interface.
    """

    language_name = None
    file_extensions = ()
    grammar_factory = None

    def __init__(self):
        if not self.language_name:
            raise ValueError("Adapter must define language_name.")

        if not self.file_extensions:
            raise ValueError("Adapter must define file_extensions.")

        if not callable(self.grammar_factory):
            raise ValueError("Adapter must define grammar_factory.")

        self.language = Language(self.grammar_factory())
        self.parser = Parser(self.language)

    def supports_file(self, file_path):
        return Path(file_path).suffix.lower() in self.file_extensions

    def parse_file(self, file_path):
        path = Path(file_path)
        source = path.read_bytes()
        tree = self.parser.parse(source)

        return {
            "path": path,
            "source": source,
            "tree": tree,
            "root_node": tree.root_node,
            "language": self.language_name,
            "has_errors": tree.root_node.has_error,
        }

    @abstractmethod
    def extract_symbols(self, parsed_file):
        """Extract declarations such as functions, classes and types."""
        raise NotImplementedError

    @abstractmethod
    def extract_relationships(self, parsed_file, symbols, repository_index):
        """Extract imports, calls, inheritance and other relationships."""
        raise NotImplementedError

    @staticmethod
    def get_text(source, node):
        return source[node.start_byte:node.end_byte].decode(
            "utf-8",
            errors="replace",
        )

    @staticmethod
    def get_lines(node):
        return (
            node.start_point.row + 1,
            node.end_point.row + 1,
        )

    @staticmethod
    def walk(node):
        yield node

        for child in node.children:
            yield from BaseLanguageAdapter.walk(child)
