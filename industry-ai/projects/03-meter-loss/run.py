from pathlib import Path
import os,sys
here=Path(__file__).resolve().parent
os.environ.setdefault('APP_KIND','meter')
os.environ.setdefault('APP_ROOT',str(here))
runtime=here/'runtime' if (here/'runtime/workplace').exists() else here.parents[1]/'workplace'
sys.path.insert(0,str(runtime))
from workplace.api import app
if __name__=='__main__':
 import uvicorn
 uvicorn.run(app,host='127.0.0.1',port=int(os.getenv('PORT','8003')))
