import os,uvicorn
if __name__=='__main__':uvicorn.run('transit.api:app',host='127.0.0.1',port=int(os.getenv('PORT','8006')))
