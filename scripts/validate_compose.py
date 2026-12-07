"""Strict Compose validation: duplicate mapping keys are errors.
Usage: python scripts/validate_compose.py docker-compose.yml [...]"""
import sys

import yaml


class StrictLoader(yaml.SafeLoader):
    pass


def _construct_mapping(loader, node, deep=False):
    keys = []
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in keys:
            raise ValueError(
                f"duplicate key {key!r} at line {key_node.start_mark.line + 1}")
        keys.append(key)
    return yaml.SafeLoader.construct_mapping(loader, node, deep=deep)


StrictLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping)


def main(paths):
    for path in paths:
        with open(path) as fh:
            data = yaml.load(fh, Loader=StrictLoader)
        services = list((data or {}).get("services", {}))
        print(f"{path}: OK services={services}")
        if path.endswith("docker-compose.yml") and services:
            worker = data["services"]["execution-worker"]
            env = worker.get("environment", {})
            netns = env.get("CANDIDATE_NETNS", "") if isinstance(env, dict) else ""
            assert "required" in str(netns), \
                "default compose must require per-candidate netns"
            assert "SYS_ADMIN" in worker.get("cap_add", []), \
                "worker supervisor needs SYS_ADMIN for unshare"
            backend = data["services"]["backend"]
            assert backend["depends_on"]["migrate"]["condition"] == \
                "service_completed_successfully"
            print("  mandatory netns + migrate gating: OK")


if __name__ == "__main__":
    main(sys.argv[1:] or ["docker-compose.yml"])
