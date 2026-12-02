"""Produce an independent repository containing a complete project and its own runtime."""
from pathlib import Path
import argparse
import shutil
ROOT=Path(__file__).resolve().parents[1]
def package(number,destination):
    project=next((ROOT/'projects').glob(f'{number:02d}-*'));dest=Path(destination)
    if dest.exists():raise ValueError('Destination must be new to prevent overwriting work.')
    shutil.copytree(project,dest,ignore=shutil.ignore_patterns('state','.env','__pycache__','.pytest_cache'))
    runtime=dest/'runtime';runtime.mkdir()
    shutil.copytree(ROOT/'workplace/workplace',runtime/'workplace',ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copytree(ROOT/'workplace/web',runtime/'web')
    shutil.copy(ROOT/'workplace/requirements.txt',dest/'requirements.txt')
    shutil.copytree(ROOT/'workplace/tests',dest/'tests',ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copy(ROOT/'workplace/verify_meter.py',dest/'verify_application.py')
    (dest/'Dockerfile').write_text('''FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY runtime/workplace /app/workplace
COPY runtime/web /app/web
COPY data /app/project/data
COPY project.json /app/project/project.json
ENV APP_KIND=meter APP_ROOT=/app/project
EXPOSE 8000
CMD ["uvicorn","workplace.api:app","--host","0.0.0.0","--port","8000"]
''')
    s=(dest/'compose.yaml').read_text().replace('context: ../..','context: .').replace('dockerfile: projects/03-meter-loss/Dockerfile','dockerfile: Dockerfile');(dest/'compose.yaml').write_text(s)
    (dest/'.dockerignore').write_text('.env\nstate\n__pycache__\n.pytest_cache\nevidence\n')
    (dest/'run.py').write_text((project/'run.py').read_text())
    return dest
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('number',type=int);p.add_argument('destination');a=p.parse_args();print(package(a.number,a.destination))
