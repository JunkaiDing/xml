import io
import json
import sys
from pathlib import Path

import fakeredis
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import exporter  # noqa: E402

SAMPLE_XML = """<config>
    <subdomains>
        <subdomain>http://secureline.tools.avast.com</subdomain>
\t\t<subdomain>  http://gf.tools.avast.com  </subdomain>
    </subdomains>
    <cookies>
        <!-- avast -->
        <cookie name="dlp-avast" host="amazon">mmm_amz_dlp_777_ppc_m</cookie>
        <cookie name="dlp-avg" host="filehippo">Mmm_fhp_dlp_779_ppc_m</cookie>
    </cookies>
</config>
"""


@pytest.fixture
def xml_file(tmp_path):
    path = tmp_path / "config.xml"
    path.write_text(SAMPLE_XML.replace("\n", "\r\n"), encoding="utf-8")  # CRLF like the original
    return path


@pytest.fixture
def client():
    return fakeredis.FakeRedis(decode_responses=True)


# --- parse_config ---------------------------------------------------------

def test_parse_subdomains_in_order_and_trimmed(xml_file):
    data = exporter.parse_config(str(xml_file))
    assert data.subdomains == ["http://secureline.tools.avast.com", "http://gf.tools.avast.com"]


def test_parse_cookies_keys_and_values_preserve_case(xml_file):
    data = exporter.parse_config(str(xml_file))
    assert data.cookies == {
        "cookie:dlp-avast:amazon": "mmm_amz_dlp_777_ppc_m",
        "cookie:dlp-avg:filehippo": "Mmm_fhp_dlp_779_ppc_m",
    }


def test_parse_empty_sections():
    data = exporter.parse_config(io.StringIO("<config><subdomains/><cookies/></config>"))
    assert data.subdomains == []
    assert data.cookies == {}


def test_parse_missing_sections():
    data = exporter.parse_config(io.StringIO("<config/>"))
    assert data.subdomains == []
    assert data.cookies == {}


def test_parse_cookie_without_host_raises():
    with pytest.raises(exporter.ConfigError, match="missing"):
        exporter.parse_config(io.StringIO('<config><cookies><cookie name="x">v</cookie></cookies></config>'))


def test_parse_malformed_xml_raises():
    with pytest.raises(exporter.ConfigError, match="Invalid XML"):
        exporter.parse_config(io.StringIO("<config><subdomains>"))


def test_parse_missing_file_raises(tmp_path):
    with pytest.raises(exporter.ConfigError, match="Cannot read"):
        exporter.parse_config(str(tmp_path / "nope.xml"))


def test_parse_rejects_entity_expansion():
    evil = (
        '<?xml version="1.0"?><!DOCTYPE c [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;">]>'
        "<config><subdomains><subdomain>&b;</subdomain></subdomains></config>"
    )
    with pytest.raises(Exception):  # defusedxml raises EntitiesForbidden
        exporter.parse_config(io.StringIO(evil))


# --- export_to_redis ------------------------------------------------------

def test_export_writes_subdomains_as_json(xml_file, client):
    exporter.export_to_redis(client, exporter.parse_config(str(xml_file)))
    assert json.loads(client.get("subdomains")) == [
        "http://secureline.tools.avast.com",
        "http://gf.tools.avast.com",
    ]


def test_export_writes_cookie_keys(xml_file, client):
    exporter.export_to_redis(client, exporter.parse_config(str(xml_file)))
    assert client.get("cookie:dlp-avast:amazon") == "mmm_amz_dlp_777_ppc_m"
    assert client.get("cookie:dlp-avg:filehippo") == "Mmm_fhp_dlp_779_ppc_m"


def test_export_returns_all_keys(xml_file, client):
    keys = exporter.export_to_redis(client, exporter.parse_config(str(xml_file)))
    assert keys == ["subdomains", "cookie:dlp-avast:amazon", "cookie:dlp-avg:filehippo"]
    assert sorted(client.keys("*")) == sorted(keys)


def test_export_empty_subdomains_writes_empty_json_list(client):
    exporter.export_to_redis(client, exporter.ConfigData())
    assert client.get("subdomains") == "[]"


# --- main / CLI -----------------------------------------------------------

def test_main_verbose_prints_every_key(xml_file, client):
    out = io.StringIO()
    assert exporter.main(["-v", str(xml_file)], client=client, out=out) == 0
    output = out.getvalue()
    assert 'subdomains = ["http://secureline.tools.avast.com", "http://gf.tools.avast.com"]' in output
    assert "cookie:dlp-avast:amazon = mmm_amz_dlp_777_ppc_m" in output
    assert "cookie:dlp-avg:filehippo = Mmm_fhp_dlp_779_ppc_m" in output


def test_main_without_verbose_prints_only_summary(xml_file, client):
    out = io.StringIO()
    assert exporter.main([str(xml_file)], client=client, out=out) == 0
    assert out.getvalue().strip() == "Exported 3 keys to Redis."
    assert client.get("cookie:dlp-avast:amazon") == "mmm_amz_dlp_777_ppc_m"


def test_main_bad_file_returns_error(tmp_path, client, capsys):
    assert exporter.main([str(tmp_path / "missing.xml")], client=client) == 1
    assert "Error" in capsys.readouterr().err


def test_main_redis_down_returns_error(xml_file, capsys):
    import redis

    down = redis.Redis(host="127.0.0.1", port=1, socket_connect_timeout=0.2)
    assert exporter.main([str(xml_file)], client=down) == 2
    assert "Redis operation failed" in capsys.readouterr().err


def test_main_requires_path():
    with pytest.raises(SystemExit):
        exporter.main([])
