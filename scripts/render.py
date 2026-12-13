#!/usr/bin/env python3
"""Translates b2b-configs into docker-compose.yml, and adds the shared settings to the .env with the secrets."""
import pathlib
import sys

import yaml

BASE = pathlib.Path(__file__).resolve().parents[1] / "docker-compose.yml"
# Containers that keep their definition in the development Compose file
SHARED = ("b2b-db", "b2b-storage", "b2b-kafka")
APPS = ("b2b-auth", "b2b-pim", "b2b-oms", "b2b-cct", "b2b-bff")
# Published only to the server itself, for its Caddy
PUBLISHED = {"b2b-bff": "127.0.0.1:${BFF_PORT:-8080}:8080", "b2b-storage": "127.0.0.1:${STORAGE_PORT:-8333}:8333"}


def healthcheck(component, service):
    url = f"http://127.0.0.1:{service['port']}{service['healthPath']}"
    # b2b-auth is a Python image, without wget
    test = (["CMD", "python", "-c", f"import urllib.request; urllib.request.urlopen('{url}')"]
            if component == "b2b-auth" else ["CMD", "wget", "-qO-", url])
    return {"test": test, "interval": "5s", "timeout": "3s", "retries": 30}


def application(component, config, available):
    names = [item["name"] for item in config.get("secrets", {}).get("items", [])]
    missing = [name for name in names if name not in available]
    if missing:
        sys.exit(f"{component}: no value for {', '.join(missing)}")
    environment = {entry["name"]: entry["value"] for entry in config.get("env", [])}
    # Secrets stay as ${NAME}: Compose takes the value from .env
    environment.update({name: f"${{{name}}}" for name in names})
    service = {
        "image": f"{config['image']['repository']}:{config['image']['tag']}",
        "restart": "unless-stopped",
        "mem_limit": config["resources"]["memory"],
        "depends_on": {name: {"condition": "service_healthy"} for name in config["dependsOn"]},
    }
    if environment:
        service["environment"] = environment
    if "healthPath" in config["service"]:
        service["healthcheck"] = healthcheck(component, config["service"])
    if component == "b2b-auth":
        service["user"] = "${APP_UID}:${APP_GID}"
        service["volumes"] = ["./keys/b2b-auth.key.pem:/run/keys/b2b-auth.key.pem:ro,z"]
    return service


def main():
    configs, env, out = pathlib.Path(sys.argv[1]), sys.argv[2], pathlib.Path(sys.argv[3])

    def load(component):
        return yaml.safe_load((configs / component / env / f"conf-pe-{env}.yaml").read_text())

    secrets = out / ".env"
    available = {line.split("=", 1)[0] for line in secrets.read_text().splitlines() if "=" in line}
    base = yaml.safe_load(BASE.read_text())["services"]
    # Ports of the development file are dropped
    services = {name: {key: value for key, value in base[name].items() if key != "ports"} for name in SHARED}
    services.update({name: application(name, load(name), available) for name in APPS})
    for name, port in PUBLISHED.items():
        services[name]["ports"] = [port]
    compose = {"name": "colima", "services": services,
               "volumes": {name: {} for name in ("db-data", "storage-data", "kafka-data")}}
    (out / "docker-compose.yml").write_text(yaml.safe_dump(compose, sort_keys=False, width=200))

    with secrets.open("a") as file:
        file.writelines(f"{entry['name']}={entry['value']}\n" for entry in load("b2b-infra")["env"])
    print(f"docker-compose.yml with {len(services)} services")


if __name__ == "__main__":
    main()
