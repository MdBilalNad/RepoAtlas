# RepoAtlas

### Repository Comprehension and Assessment System

RepoAtlas is a repository analysis and comprehension assessment tool that helps students explore, understand, and evaluate the structure of software projects.

It accepts a public GitHub repository URL, analyzes its source code, builds a basic dependency graph, and generates questions to assess how well a user understands the repository.

## Features

- **GitHub Repository Analysis:** Clone and analyze public GitHub repositories.
- **Multi-Language Support:** Analyze Python, JavaScript, TypeScript, Java, C, C++, Go, and Rust.
- **Code Structure Extraction:** Identify modules, classes, functions, methods, and imports.
- **Dependency Graph:** Build relationships between code entities, including calls and containment.
- **Cross-File Resolution:** Resolve supported relationships across multiple source files.
- **Graph Correction:** Add or remove relationships to correct the generated dependency graph.
- **Question Generation:** Generate repository comprehension questions using extracted code structure and graph relationships.
- **MCQ Assessment:** Evaluate repository understanding through multiple-choice questions.
- **Answer Evaluation:** Score submitted answers and provide explanations with supporting evidence.
- **Assessment Dashboard:** View repository analysis and assessment results through a web interface.

## Supported Languages

| Language | Support |
|---|---|
| Python | Yes |
| JavaScript | Yes |
| TypeScript | Yes |
| Java | Yes |
| C | Yes |
| C++ | Yes |
| Go | Yes |
| Rust | Yes |

Language support depends on the available parser and the constructs recognized by the analysis pipeline.

## Technology Stack

**Backend**
- Python
- FastAPI
- Pydantic
- Uvicorn

**Code Analysis**
- Tree-sitter
- Language-specific Tree-sitter grammars

**Frontend**
- HTML
- CSS
- JavaScript

**Testing**
- Pytest

## Project Structure

```text
RepoAtlas/
│
├── extractor/
│   ├── adapters/
│   ├── resolvers/
│   ├── cli.py
│   ├── comparison.py
│   ├── correction_engine.py
│   ├── cross_file_resolver.py
│   ├── evaluator.py
│   ├── evidence_validator.py
│   ├── graph_builder.py
│   ├── graph_utils.py
│   ├── language_detector.py
│   ├── mcq_assessment.py
│   ├── models.py
│   ├── parser.py
│   ├── parser_registry.py
│   ├── quality_gate.py
│   ├── question_bank.py
│   ├── question_generator.py
│   ├── regeneration_engine.py
│   ├── repository_manager.py
│   ├── server.py
│   └── universal_parser.py
│
├── questions/
├── tests/
├── validation_repo/
├── workspace/
│
├── web/
│   ├── index.html
│   └── static/
│       ├── app.js
│       └── style.css
│
├── output/
├── requirements.txt
└── README.md
```

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/MdBilalNad/RepoAtlas.git
cd RepoAtlas
```

### 2. Create a virtual environment

Windows PowerShell:

```powershell
python -m venv .venv
```

### 3. Activate the environment

```powershell
.venv\Scripts\Activate.ps1
```

### 4. Install dependencies

```powershell
python -m pip install -r requirements.txt
```

## Running the Application

Start the FastAPI server from the project root:

```powershell
python -m uvicorn extractor.server:app
```

Open the application in your browser:

```text
http://127.0.0.1:8000
```

**Important:** Run without Uvicorn's `--reload` option during repository analysis. The application stores background analysis job information in memory, and automatic reloads can interrupt running jobs.

## How It Works

1. **Repository Input:** The user submits a public GitHub repository URL.
2. **Repository Cloning:** RepoAtlas retrieves the repository into its local workspace.
3. **Language Detection:** The system identifies supported programming languages.
4. **Code Parsing:** Tree-sitter extracts relevant source-code structures.
5. **Graph Construction:** Extracted entities and relationships are organized into a dependency graph.
6. **Cross-File Resolution:** The system attempts to connect supported references across files.
7. **Graph Correction:** Users can review and correct graph relationships.
8. **Question Generation:** Comprehension questions are generated from repository analysis data.
9. **Assessment:** Users answer generated questions and MCQs.
10. **Evaluation:** Answers are evaluated and results are presented through the interface.

## Testing

Run the project test suite:

```powershell
python -m pytest tests -q
```

The tests cover selected components such as parsing, graph construction, evidence validation, repository management, question generation, and assessment evaluation.

## API Overview

The FastAPI backend provides endpoints for repository analysis and assessment workflows.

| Endpoint | Method | Purpose |
|---|---|---|
| `/api/health` | GET | Check server health |
| `/api/repositories/analyze` | POST | Start repository analysis |
| `/api/repositories/jobs/{job_id}` | GET | Retrieve analysis job status |
| `/api/repositories/active` | GET | Retrieve active repository information |
| `/api/graph` | GET | Retrieve dependency graph |
| `/api/questions` | GET | Retrieve generated questions |
| `/api/corrections` | POST | Apply graph corrections |
| `/api/corrections/history` | GET | Retrieve correction history |
| `/api/corrections/undo` | POST | Undo a correction |
| `/api/mcq/questions` | GET | Retrieve MCQ questions |
| `/api/mcq/submit` | POST | Submit MCQ answers |

## Project Scope and Limitations

RepoAtlas is designed as an academic project and a practical demonstration of repository analysis and software comprehension assessment.

Some limitations include:

- Dependency resolution is not equivalent to complete semantic understanding of a programming language.
- Cross-file relationship detection depends on supported parser information and resolution rules.
- Dynamic runtime behavior cannot be fully inferred from static source-code analysis.
- Analysis accuracy may vary with repository size, language features, and project structure.
- The system currently focuses on public GitHub repositories.

## Future Enhancements

Potential future improvements include:

- Additional programming language support.
- Improved cross-file dependency resolution.
- More comprehensive comprehension question types.
- Enhanced assessment reports.
- Better visualization of large dependency graphs.

## Author

**Mohammad Bilal Nadeem**

B.Tech Computer Science and Engineering  
Integral University, Lucknow

GitHub: [MdBilalNad](https://github.com/MdBilalNad)

---

*RepoAtlas is an academic software project focused on understanding software repositories through static code analysis, dependency relationships, and comprehension assessment.*