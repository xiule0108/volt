"""Synthetic deterministic hourly experiment. No historical observations."""
from math import cos, pi, sin
from pathlib import Path
import csv
import hashlib
import sys


def year():
    for h in range(8760):
        daily = 2*pi*(h % 24 - 16)/24
        season = 2*pi*(h/24 - 15)/365
        weekday = 2*pi*(h // 24 % 7)/7
        load = 0.94 + 0.065*cos(daily) + 0.022*cos(season) + 0.012*cos(weekday)
        reactive = load + 0.008*sin(daily)
        production = 0.94 + 0.046*cos(daily) + 0.019*cos(season) + 0.01*sin(weekday)
        yield [round(x, 9) for x in (load, reactive, production)]


def save(path):
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open('w', newline='') as handle:
        writer = csv.writer(handle, lineterminator='\n')
        writer.writerow(['load_p','load_q','source_p'])
        writer.writerows(year())
    return hashlib.sha256(path.read_bytes()).hexdigest()


if __name__ == '__main__':
    path = Path(sys.argv[1] if len(sys.argv)>1 else 'out/year.csv')
    print(save(path), path)
