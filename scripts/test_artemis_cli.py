"""Pruebas de la consola sin modificar contenedores."""
import runpy
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

cli = runpy.run_path(str(Path(__file__).resolve().parents[1] / "artemis"))
operate = cli["operate"]
names = ["postgres", "openbao", "openbao-unseal", "artemis-api", "artemis-web"]


class ConsoleTests(unittest.TestCase):
    def setUp(self):
        self.phase = Mock()
        overrides = patch.dict(operate.__globals__, phase=self.phase, doctor=Mock(), dashboard=Mock())
        overrides.start()
        self.addCleanup(overrides.stop)

    def commands(self):
        return [call.args[1:] for call in self.phase.call_args_list]

    def test_start_order(self):
        operate("start", names)
        commands = self.commands()
        self.assertEqual(commands[0][-1], "openbao")
        self.assertEqual(commands[1][-1], "openbao-unseal")
        self.assertIn("--wait", commands[2])
        self.assertEqual([cmd[-1] for cmd in commands[-2:]], names[-2:])
        self.assertTrue(all("--force-recreate" not in cmd for cmd in commands))

    def test_failed_unseal_blocks_startup(self):
        self.phase.side_effect = [None, cli["Failure"]("sellado")]
        with self.assertRaises(cli["Failure"]):
            operate("start", names)
        self.assertEqual(len(self.commands()), 2)

    def test_only_recreate_application(self):
        for action in ("restart", "deploy"):
            self.phase.reset_mock()
            operate(action, names)
            commands = self.commands()
            self.assertEqual(commands[0][0] == "build", action == "deploy")
            self.assertEqual([cmd[-1] for cmd in commands if "--force-recreate" in cmd], names[-2:])

    def test_stop_preserves_volumes(self):
        operate("stop", names)
        self.assertEqual(self.commands(), [("stop",)])

    def test_manual_mode(self):
        operate("start", ["postgres", *names[-2:]])
        self.assertFalse(any("openbao-unseal" in cmd for cmd in self.commands()))

    def test_compose_json_formats(self):
        row = '{"Service":"postgres","State":"running","Health":"unhealthy"}'
        for output in (row + "\n", "[" + row + "]"):
            snapshot = cli["snapshot"]
            with patch.dict(snapshot.__globals__, compose=Mock(return_value=output)):
                self.assertEqual(cli["state"](snapshot()["postgres"])[1], "31")
