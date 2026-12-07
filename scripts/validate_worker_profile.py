"""CI test-container profile must match production worker profile."""
import pathlib
import sys

import yaml

root = pathlib.Path(__file__).resolve().parents[1]
compose = yaml.safe_load((root / "docker-compose.yml").read_text())
worker = compose["services"]["execution-worker"]
ci = (root / ".github/workflows/compose-integration.yml").read_text()

assert worker["cap_drop"] == ["ALL"], worker["cap_drop"]
assert set(worker["cap_add"]) == {"SYS_ADMIN", "NET_ADMIN", "SETPCAP", "SETUID", "SETGID", "CHOWN", "KILL", "DAC_OVERRIDE", "FOWNER"}
assert "no-new-privileges:true" in worker["security_opt"]
assert worker["network_mode"] == "none" and worker["read_only"] is True
for token in ("--cap-drop ALL", "--cap-add SYS_ADMIN",
              "--cap-add NET_ADMIN", "--cap-add SETPCAP", "--cap-add SETUID", "--cap-add SETGID", "--cap-add CHOWN", "--cap-add KILL", "--cap-add DAC_OVERRIDE", "--cap-add FOWNER",
              "--security-opt no-new-privileges:true",
              "--network none", "--read-only", "--pids-limit 128"):
    assert token in ci, f"CI missing {token}"
assert "--privileged" not in ci
print("worker profile equivalence: OK "
      f"cap_drop=ALL cap_add={sorted(worker['cap_add'])} "
      "no-new-privileges network=none read_only pids=128")
