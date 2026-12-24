"""Use HA's native validator rather than whichever library happens to be installed."""
import ast
import importlib.util
from pathlib import Path
from types import ModuleType
import unittest
from unittest.mock import Mock

_PATH = Path(__file__).parents[1] / "custom_components/concierge_ha_integration/schema.py"


class SchemaSelectionTests(unittest.TestCase):
    def setUp(self):
        tree = ast.parse(_PATH.read_text())
        method = next(node for node in tree.body if getattr(node, "name", "") == "schema_module")
        self.import_module = Mock(return_value=ModuleType("selected"))
        namespace = {"import_module": self.import_module, "ModuleType": ModuleType}
        exec(ast.unparse(method), namespace)
        self.select = namespace["schema_module"]

    def test_voluptuous_is_used_when_it_is_native_to_ha(self):
        schema = type("Schema", (), {"__module__": "voluptuous.schema_builder"})()
        self.assertIs(self.select(schema), self.import_module.return_value)
        self.import_module.assert_called_once_with("voluptuous")

    def test_probatio_is_used_when_it_is_native_to_ha(self):
        schema = type("Schema", (), {"__module__": "probatio.schema"})()
        self.assertIs(self.select(schema), self.import_module.return_value)
        self.import_module.assert_called_once_with("probatio")

    def test_unknown_engine_does_not_silently_choose_an_incompatible_validator(self):
        with self.assertRaises(RuntimeError):
            self.select(object())
        self.import_module.assert_not_called()


class InstalledHomeAssistantSchemaTests(unittest.TestCase):
    def test_native_schema_validates_required_fields_in_each_ci_environment(self):
        try:
            from homeassistant.helpers import config_validation as cv
        except ModuleNotFoundError as err:
            if err.name == "homeassistant":
                self.skipTest("Home Assistant is not installed locally; both CI environments run this check")
            raise
        spec = importlib.util.spec_from_file_location("concierge_schema_compat", _PATH)
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertIs(module.vol.Schema, type(cv.PLATFORM_SCHEMA))
        schema = module.vol.Schema({module.vol.Required("customer_number"): str})
        self.assertEqual(schema({"customer_number": "00123"}), {"customer_number": "00123"})
        with self.assertRaises(module.vol.Invalid):
            schema({"customer_number": 123})
