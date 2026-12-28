# Reliability matrix adapter: the Python client. Usage: py_adapter.py NAME   (env: AGENT_SITES_URL, KEY, FRESH=1)
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "python"))
import agent_sites as a

name = sys.argv[1]
try:
    key = a.create_account() if os.environ.get("FRESH") else os.environ["KEY"]
    a.create_site(key, name)
    a.list_files(key, name)
    a.put_file(key, name, "index.html", "<h1>hi</h1>", if_none_match="*")
    print("OK")
except Exception as e:
    print(f"{type(e).__name__}: {e}", file=sys.stderr); sys.exit(1)
