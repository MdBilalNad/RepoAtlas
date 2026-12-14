import argparse
import json
from pathlib import Path

from .parser import PythonGraphExtractor


def render_mermaid(graph):

    lines = ["flowchart TD"]

    for node in graph["nodes"]:
        label = f'{node["kind"]}: {node["name"]}'
        lines.append(f'  {node["id"]}["{label}"]')

    for edge in graph["edges"]:

        label = f'{edge["kind"]} ({edge["confidence_tier"]})'

        if edge["confidence_tier"] == "A":
            arrow = "-->"
        elif edge["confidence_tier"] == "B":
            arrow = "-.->"
        else:
            arrow = "-.-"

        lines.append(
            f'  {edge["source"]} {arrow}|{label}| {edge["target"]}'
        )

    return "\n".join(lines)


def main():

    parser = argparse.ArgumentParser(
        description="RepoAtlas Python Repository Extractor"
    )

    parser.add_argument("repository")
    parser.add_argument(
        "--output",
        default="output/graph.json"
    )

    args = parser.parse_args()

    extractor = PythonGraphExtractor()
    graph = extractor.extract(args.repository)
    data = graph.to_dict()

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)

    output.write_text(
        json.dumps(data, indent=2),
        encoding="utf-8"
    )

    mermaid_path = output.with_suffix(".mmd")

    mermaid_path.write_text(
        render_mermaid(data),
        encoding="utf-8"
    )

    print("\n========== REPOATLAS ==========")
    print(f"Repository: {data['repo_metadata']['name']}")
    print(f"Nodes extracted: {len(data['nodes'])}")
    print(f"Edges extracted: {len(data['edges'])}")
    print(f"JSON: {output.resolve()}")
    print(f"Mermaid: {mermaid_path.resolve()}")
    print("================================\n")


if __name__ == "__main__":
    main()
