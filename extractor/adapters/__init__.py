
from extractor.adapters.c_adapter import CAdapter
from extractor.adapters.cpp_adapter import CppAdapter
from extractor.adapters.go_adapter import GoAdapter
from extractor.adapters.java_adapter import JavaAdapter
from extractor.adapters.javascript_adapter import JavaScriptAdapter
from extractor.adapters.python_adapter import PythonAdapter
from extractor.adapters.rust_adapter import RustAdapter
from extractor.adapters.typescript_adapter import TypeScriptAdapter

ALL_ADAPTERS = [
    PythonAdapter,
    JavaScriptAdapter,
    TypeScriptAdapter,
    JavaAdapter,
    CAdapter,
    CppAdapter,
    GoAdapter,
    RustAdapter,
]
