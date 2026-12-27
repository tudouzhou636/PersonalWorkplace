"""Kill only a synthetic child on the second read, after its retry checkpoint commits."""
import subprocess
import sys
from backend import config_manager as cm, database

CHILD = """
import json, os, sys, time
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from datetime import datetime
from backend import config_manager as cm
from backend.agent import runner, study, library
from backend.app import create, secret
from backend.database import rows, TZ
from backend.routers import materials
cm.DATA = Path(sys.argv[1])
for module in (runner, study, library):
    patch.object(module,'now',return_value=datetime(2030,1,2,8,tzinfo=TZ)).start()
client = TestClient(create(), headers={'x-workspace':secret})
def crash(*args, **kwargs):
    step = json.loads(rows('SELECT steps FROM tasks')[0]['steps'])[2]
    if step['attempts'] == 1:
        raise TimeoutError('PRIVATE_TIMEOUT')
    if step.get('last_error') == 'timeout' and step['attempts'] == 2:
        os._exit(19)
    os._exit(20)
with patch('socket.create_connection', side_effect=AssertionError), patch.object(materials,'details',side_effect=crash):
    client.post('/api/chat/'+sys.argv[2]+'/tasks', json=json.loads(sys.argv[3]))
    time.sleep(10)
"""


def interrupt(case, request):
    import json
    result = subprocess.run([sys.executable, '-B', '-c', CHILD, str(cm.DATA), case.cid,
                             json.dumps(dict(request, request_id='crash'))],
                            timeout=30, capture_output=True)
    case.assertEqual(result.returncode, 19)
    database.init()
    task = case.c.get(case.path+'/tasks').json()
    case.url = '/api/tasks/'+task['id']
    case.j = task
    return task
