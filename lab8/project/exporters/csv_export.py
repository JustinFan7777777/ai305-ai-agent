import csv
import io

FIELDS = ("id", "title", "status")


def render_csv(tasks):
    # csv.writer 负责处理逗号、双引号和换行符等 CSV 特殊字符。
    # 使用 StringIO 让 writer 直接生成字符串，保持现有 CLI 接口不变。
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(FIELDS)
    for task in tasks:
        writer.writerow([task[field] for field in FIELDS])
    return output.getvalue()
