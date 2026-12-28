"""List this account's ex-loop-* sites on the live service and delete leftovers.
Usage: AGENT_SITES_API_KEY=... python check_sites.py [--delete]   (run from the testing/ dir's parent siblings, e.g. ../python)"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "python"))
import agent_sites as c
key = os.environ["AGENT_SITES_API_KEY"]
sites = c._call("GET", "/api/v1/sites", key)
names = [s["name"] if isinstance(s, dict) else s for s in (sites.get("sites", sites) if isinstance(sites, dict) else sites)]
left = [n for n in names if n.startswith("ex-loop-")]
print("ex-loop leftovers:", left)
if "--delete" in sys.argv:
    for n in left:
        c.delete_site(key, n); print("deleted", n)
