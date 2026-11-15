"""Dashboard providers, the dashboard inspection script and the admin-only datasource list."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import jinja2
import yaml

ROLE = Path(__file__).resolve().parents[2] / "roles/horde_monitoring"
INSPECT = ROLE / "files/inspect_dashboards.py"


def render(template, **overrides):
    values = yaml.safe_load((ROLE / "defaults/main.yml").read_text())
    values.update(horde_monitoring__public_org_exists=True)
    values.update(overrides)
    env = jinja2.Environment(undefined=jinja2.StrictUndefined)
    env.filters["bool"] = bool
    return yaml.safe_load(env.from_string((ROLE / "templates" / template).read_text()).render(values))


def load_inspect_module():
    spec = importlib.util.spec_from_file_location("inspect_dashboards", INSPECT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DashboardProviderTest(unittest.TestCase):
    def test_infra_provider_builds_folders_from_directories(self):
        providers = {p["name"]: p for p in render("grafana-dashboards.yml.j2")["providers"]}
        infra = providers["infra"]
        self.assertTrue(infra["options"]["foldersFromFilesStructure"])
        # Grafana requires folder and folderUid to be empty with foldersFromFilesStructure.
        self.assertNotIn("folder", infra)
        self.assertNotIn("folderUid", infra)

    def test_app_and_public_providers_stay_flat(self):
        providers = {p["name"]: p for p in render("grafana-dashboards.yml.j2")["providers"]}
        self.assertEqual(providers["app"]["folder"], "AI Horde")
        self.assertEqual(providers["public"]["folder"], "")
        self.assertFalse(providers["app"]["options"]["foldersFromFilesStructure"])
        self.assertFalse(providers["public"]["options"]["foldersFromFilesStructure"])

    def test_infra_provider_absent_when_disabled(self):
        config = render("grafana-dashboards.yml.j2", horde_monitoring_grafana_provision_infra_dashboards=False)
        self.assertNotIn("infra", [p["name"] for p in config["providers"]])


class AdminOnlyDatasourceListTest(unittest.TestCase):
    def test_list_covers_every_admin_org_uid_and_no_public_uid(self):
        config = render(
            "grafana-datasources.yml.j2",
            horde_monitoring_alertmanager_url="http://alertmanager:9093",
            horde_monitoring_grafana_public_loki_enabled=True,
            horde_monitoring_grafana_public_tempo_enabled=True,
            horde_monitoring_grafana_public_pyroscope_enabled=True,
        )
        defaults = yaml.safe_load((ROLE / "defaults/main.yml").read_text())
        admin_only = set(defaults["horde_monitoring_grafana_admin_only_datasource_uids"])
        admin_uids = {d["uid"] for d in config["datasources"] if d["orgId"] == 1}
        public_uids = {d["uid"] for d in config["datasources"] if d["orgId"] != 1}
        self.assertEqual(admin_only, admin_uids)
        self.assertFalse(admin_only & public_uids)


class InspectDashboardsTest(unittest.TestCase):
    def test_collects_every_datasource_reference_shape(self):
        module = load_inspect_module()
        dashboard = {
            "uid": "example",
            "panels": [
                {"datasource": {"type": "loki", "uid": "loki-app"}},
                {"datasource": "Infrastructure"},
                {"targets": [{"datasource": {"type": "prometheus", "uid": "${datasource}"}}]},
            ],
            "jsonData": {"tracesToLogsV2": {"datasourceUid": "loki-infra"}},
        }
        self.assertEqual(module.dashboard_uid(dashboard), "example")
        self.assertEqual(
            module.datasource_uids(dashboard),
            {"loki-app", "Infrastructure", "${datasource}", "loki-infra"},
        )

    def test_v2_export_uid_comes_from_metadata_name(self):
        module = load_inspect_module()
        self.assertEqual(module.dashboard_uid({"metadata": {"name": "v2-uid"}, "spec": {}}), "v2-uid")
        self.assertIsNone(module.dashboard_uid({"spec": {}}))

    def test_cli_reports_each_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "Hosts" / "node.json"
            path.parent.mkdir()
            path.write_text(json.dumps({"uid": "node", "panels": [{"datasource": {"uid": "mimir-infra"}}]}))
            result = subprocess.run(
                [sys.executable, str(INSPECT), str(path)], check=True, capture_output=True, text=True
            )
        self.assertEqual(json.loads(result.stdout), {str(path): {"uid": "node", "datasource_uids": ["mimir-infra"]}})


if __name__ == "__main__":
    unittest.main()
