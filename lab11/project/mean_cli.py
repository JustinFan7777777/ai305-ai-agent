import sys

from stats import mean

values = [float(value) for value in sys.argv[1:]]
print(f"Mean: {mean(values)}")
