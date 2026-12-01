import argparse
from pathlib import Path
from .experiment import run
p=argparse.ArgumentParser();p.add_argument('--offline',action='store_true');p.add_argument('--epochs',type=int,default=15);p.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1]);p.add_argument('--start',default='2026-09-01');p.add_argument('--end',default='2026-11-30');a=p.parse_args();run(a.root,a.offline,a.epochs,a.start,a.end)
