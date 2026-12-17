"""Export subdomains and cookies from an XML config file to Redis."""

import argparse
import json
import os
import sys
from dataclasses import dataclass, field

import redis
from defusedxml import ElementTree as ET

SUBDOMAINS_KEY = "subdomains"
COOKIE_KEY_FORMAT = "cookie:{name}:{host}"


class ConfigError(Exception):
    """Raised when the XML config is missing, malformed or incomplete."""


@dataclass
class ConfigData:
    subdomains: list = field(default_factory=list)
    cookies: dict = field(default_factory=dict)  # redis key -> value


def _text(element):
    return (element.text or "").strip()


def parse_config(source):
    """Parse an XML config from a file path or file-like object.

    defusedxml rejects DTD entity tricks (XXE, billion laughs).
    """
    try:
        root = ET.parse(source).getroot()
    except ET.ParseError as exc:
        raise ConfigError(f"Invalid XML: {exc}") from exc
    except OSError as exc:
        raise ConfigError(f"Cannot read config: {exc}") from exc

    data = ConfigData()

    for element in root.iterfind("./subdomains/subdomain"):
        value = _text(element)
        if value:
            data.subdomains.append(value)

    for element in root.iterfind("./cookies/cookie"):
        name = (element.get("name") or "").strip()
        host = (element.get("host") or "").strip()
        if not name or not host:
            raise ConfigError(
                f"Cookie element is missing 'name' or 'host': {ET.tostring(element, encoding='unicode').strip()}"
            )
        data.cookies[COOKIE_KEY_FORMAT.format(name=name, host=host)] = _text(element)

    return data


def export_to_redis(client, data):
    """Write all data atomically; return the saved keys in write order."""
    pipe = client.pipeline(transaction=True)
    pipe.set(SUBDOMAINS_KEY, json.dumps(data.subdomains))
    for key, value in data.cookies.items():
        pipe.set(key, value)
    pipe.execute()
    return [SUBDOMAINS_KEY, *data.cookies.keys()]


def build_arg_parser():
    parser = argparse.ArgumentParser(description="Export XML config data to Redis.")
    parser.add_argument("-v", "--verbose", action="store_true", help="print all keys saved to Redis")
    parser.add_argument("xml_path", help="path to the XML config file")
    return parser


def main(argv=None, client=None, out=sys.stdout):
    args = build_arg_parser().parse_args(argv)

    try:
        data = parse_config(args.xml_path)
    except ConfigError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if client is None:
        client = redis.Redis(
            host=os.environ.get("REDIS_HOST", "localhost"),
            port=int(os.environ.get("REDIS_PORT", "6379")),
            decode_responses=True,
        )

    try:
        keys = export_to_redis(client, data)
        if args.verbose:
            # Read back from Redis so the output reflects what was actually stored.
            for key, value in zip(keys, client.mget(keys)):
                print(f"{key} = {value}", file=out)
    except redis.RedisError as exc:
        print(f"Error: Redis operation failed: {exc}", file=sys.stderr)
        return 2

    print(f"Exported {len(keys)} keys to Redis.", file=out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
