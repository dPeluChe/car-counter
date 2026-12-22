#!/usr/bin/env python3
"""Corre toda la suite repartida en procesos y resume solo los fallos."""
import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def groups(files, jobs):
    """Reparte por tamaño: los archivos grandes suelen ser los lentos."""
    parts = [[0, []] for _ in range(min(jobs, len(files)))]
    for path in sorted(files, key=lambda item: -item.stat().st_size):
        smallest = min(parts, key=lambda part: part[0])
        smallest[0] += path.stat().st_size
        smallest[1].append(str(path))
    return [names for _, names in parts]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args(argv)
    if args.jobs < 1:
        parser.error("--jobs debe ser positivo")
    began = time.time()
    running = [subprocess.Popen([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *names],
                                cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
               for names in groups(sorted((ROOT / "tests").glob("test_*.py")), args.jobs)]
    failed = False
    for process in running:
        output = process.communicate()[0]
        failed |= process.returncode != 0
        print(output if process.returncode else output.strip().splitlines()[-1])
    print(f"{'FALLÓ' if failed else 'ok'} en {time.time() - began:.0f} s")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
