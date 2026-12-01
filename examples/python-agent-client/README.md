# Python agent starter

```bash
pip install -e sdk/python
export SERVERMIND_AGENT_KEY=smk_...
export SERVERMIND_SERVER=sandbox-1
python examples/python-agent-client/main.py
```

The example claims a lease, runs `uname -a`, and releases the lease in a
`finally` block. Point `SERVERMIND_URL` at a non-default backend port when
needed.
