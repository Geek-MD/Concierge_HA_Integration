"""Verify the IMAP login probe and the corresponding success log."""
import ast
import imaplib
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock

_CONFIG_FLOW = (
    Path(__file__).parents[1] / "custom_components" / "concierge_ha_integration"
    / "config_flow.py"
)


class ImapConfigurationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        module = ast.parse(_CONFIG_FLOW.read_text())
        source = next(node for node in module.body if getattr(node, "name", None) == "validate_imap_connection")
        self.server = Mock(spec=imaplib.IMAP4_SSL)
        self.connect = Mock(return_value=self.server)
        self.log = Mock()
        self.cannot_connect = type("CannotConnect", (Exception,), {})
        namespace = {
            "imaplib": SimpleNamespace(IMAP4_SSL=self.connect, IMAP4=imaplib.IMAP4),
            "CONF_IMAP_SERVER": "server", "CONF_IMAP_PORT": "port",
            "CONF_EMAIL": "email", "CONF_PASSWORD": "password",
            "_LOGGER": Mock(), "async_log_task": self.log,
            "CannotConnect": self.cannot_connect,
            "InvalidAuth": type("InvalidAuth", (Exception,), {}),
        }
        exec("from __future__ import annotations\n" + ast.unparse(source), namespace)
        self.validate = namespace["validate_imap_connection"]

        async def executor(fn):
            return fn()

        self.hass = SimpleNamespace(async_add_executor_job=executor)
        self.config = {"server": "mail.example.test", "port": 993, "email": "test", "password": "dummy"}

    async def test_successful_login_is_logged(self):
        await self.validate(self.hass, self.config)
        self.connect.assert_called_once_with("mail.example.test", 993, timeout=30)
        self.server.login.assert_called_once_with("test", "dummy")
        self.server.logout.assert_called_once()
        self.log.assert_called_once_with(self.hass, "Conexión IMAP verificada al configurar Concierge")

    async def test_eof_during_login_is_reported_as_connection_error(self):
        self.server.login.side_effect = imaplib.IMAP4.abort("socket error: EOF")
        with self.assertRaises(self.cannot_connect):
            await self.validate(self.hass, self.config)
        self.server.logout.assert_called_once()
        self.log.assert_not_called()


class OptionsPersistenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_reconfiguring_imap_preserves_household_address(self):
        tree = ast.parse(_CONFIG_FLOW.read_text())
        owner_class = next(node for node in tree.body if getattr(node, "name", "") == "OptionsFlowHandler")
        method = next(node for node in owner_class.body if getattr(node, "name", "") == "async_step_init")
        namespace = {"validate_imap_connection": AsyncMock()}
        exec("from __future__ import annotations\n" + ast.unparse(method), namespace)
        entry = SimpleNamespace(data={}, options={"address": "42 Main Street", "addon_api_token": "test-token"})
        owner = SimpleNamespace(config_entry=entry, hass=Mock(), async_create_entry=Mock())
        await namespace["async_step_init"](owner, {"password": "new-test-password"})
        owner.async_create_entry.assert_called_once_with(title="", data={
            "address": "42 Main Street", "addon_api_token": "test-token", "password": "new-test-password",
        })
