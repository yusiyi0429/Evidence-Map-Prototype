#!/bin/sh
# Container start. Load the claims into Neo4j once it accepts connections, make the synthetic personas if the
# runtime volume has none, then serve. A restart therefore resets the graph to the YAML, like /api/rebuild.
set -eu

wait_for_neo4j='
import os, socket, sys, time, urllib.parse
url = urllib.parse.urlparse(os.environ["NEO4J_URI"])
for _ in range(60):
    try:
        socket.create_connection((url.hostname, url.port or 7687), 2).close()
        sys.exit(0)
    except OSError:
        time.sleep(2)
sys.exit("Neo4j did not accept connections within 2 minutes")
'
python -c "$wait_for_neo4j"

tries=0
until python -m pipeline.build; do
    tries=$((tries + 1))
    [ "$tries" -lt 5 ] || { echo "start.sh: pipeline.build failed $tries times" >&2; exit 1; }
    sleep 5
done

[ -f runtime/personas/P1/days.json ] || python -m demo.synth_data
exec uvicorn demo.app:app --host 0.0.0.0 --port 8765
