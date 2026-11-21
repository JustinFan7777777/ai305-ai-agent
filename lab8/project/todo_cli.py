import argparse
import sys

from exporters.csv_export import render_csv
from task_store import load_tasks


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", action="store_true")
    args = parser.parse_args()
    tasks = load_tasks()
    if args.csv:
        sys.stdout.write(render_csv(tasks))
    else:
        for task in tasks:
            print(f"{task['id']}: {task['title']} [{task['status']}]")


if __name__ == "__main__":
    main()
