"""Exécute le vrai lanceur Windows avec un processus Flask factice, sans base ni SMTP."""
import os
import shutil
import subprocess
import sys
from pathlib import Path
import pytest


@pytest.mark.skipif(sys.platform != "win32", reason="Lanceur Windows")
@pytest.mark.parametrize("externe", [None, "sqlite:///externe.db"])
def test_lanceur_respecte_la_meme_configuration_env_que_flask(tmp_path, externe):
    root=Path(__file__).resolve().parents[1]
    shutil.copy2(root/"Demarrer_Surveillance.cmd",tmp_path/"Demarrer_Surveillance.cmd")
    scripts=tmp_path/".venv/Scripts";scripts.mkdir(parents=True)
    shutil.copy2(sys.executable,scripts/"python.exe")
    shutil.copy2(Path(sys.prefix)/"pyvenv.cfg",tmp_path/".venv/pyvenv.cfg")
    (tmp_path/".env").write_text("DATABASE_URL=mysql+pymysql://configuration_test/base\n")
    fake=tmp_path/"fake";fake.mkdir()
    (fake/"flask.py").write_text("import os\nfrom dotenv import load_dotenv\nload_dotenv('.env')\nprint(os.environ.get('DATABASE_URL'))\n")
    env=os.environ.copy()
    env.pop("DATABASE_URL",None)
    if externe:
        env["DATABASE_URL"]=externe
    env["PYTHONPATH"]=str(fake)+os.pathsep+str(Path(sys.prefix)/"Lib/site-packages")
    r=subprocess.run([env.get("COMSPEC","cmd.exe"),"/d","/c",str(tmp_path/"Demarrer_Surveillance.cmd")],
                     capture_output=True,text=True,env=env,timeout=15)
    assert r.returncode==0,r.stderr
    assert r.stdout.strip()==(externe or "mysql+pymysql://configuration_test/base")
