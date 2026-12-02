from pathlib import Path
import os

PACKAGE=Path(__file__).resolve().parents[1]
INDUSTRY=Path(__file__).resolve().parents[2]
def kind():return os.getenv('APP_KIND','meter')
def root():
    if os.getenv('APP_ROOT'):return Path(os.environ['APP_ROOT'])
    if (INDUSTRY/'project.json').exists():return INDUSTRY
    return INDUSTRY/'projects'/'03-meter-loss'
def database_url():
    value=os.getenv('DATABASE_URL')
    if value:
        return value.replace('postgresql://','postgresql+psycopg://',1) if value.startswith('postgresql://') else value
    p=root()/'state';p.mkdir(parents=True,exist_ok=True)
    return 'sqlite:///'+str(p/(kind()+'.sqlite'))
