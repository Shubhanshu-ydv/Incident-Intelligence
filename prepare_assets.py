"""Rebuild local fixtures and verify the two inference models without touching a database."""

import argparse
from pathlib import Path

import corpus4
import corpus5
import generate_campus


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-only", action="store_true", help="Skip model downloads")
    args = parser.parse_args()
    if Path.cwd() != Path(__file__).resolve().parent:
        parser.error("Run from the repository root.")
    generate_campus.export()
    corpus4.export()
    corpus5.export()
    if not args.data_only:
        import benchmark_models
        import model

        model.download()
        benchmark_models.download(names={"ms-marco-MiniLM-L-6-v2"})
        if len(model.embed(["campus network"])[0]) != 384:
            raise RuntimeError("Expected 384-dimensional embeddings.")
        print("Local models verified.")


if __name__ == "__main__":
    main()
