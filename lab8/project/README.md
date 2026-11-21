# Task exporter

Run `python todo_cli.py` to list tasks, or `python todo_cli.py --csv` to export them.
The CSV columns are id, title, status, in that order. Every title must survive a CSV round trip,
including commas, quotation marks, and newlines. Keep row order and the ordinary listing unchanged.

The input is `data/tasks.json`. The exporter is in `exporters/csv_export.py`.
Use the Python standard library. Print exports to standard output.
