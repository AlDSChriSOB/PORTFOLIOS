from pathlib import Path
import secrets
p=Path(__file__).resolve().parent/'.env'
with p.open('x') as f:
 f.write('DB_PASSWORD='+secrets.token_hex(16)+'\nAPP_TOKEN='+secrets.token_hex(24)+'\n')
print('Created .env with local credentials. Keep it private; enter APP_TOKEN in the application to open the workspace.')
