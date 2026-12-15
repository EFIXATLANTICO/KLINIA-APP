import unittest
from unittest.mock import MagicMock, patch

from app import main


class ProtectedStartupTests(unittest.TestCase):
    def setUp(self):
        settings = main.settings.model_copy(update={
            "app_env": "staging", "verify_only_startup": True,
            "jwt_secret": "x" * 40, "cors_origins": "https://example.invalid",
            "superadmin_email": "admin@example.invalid", "superadmin_password": "unused",
            "stripe_secret_key": None,
        })
        self.start = self.enterContext(patch.object(main, "settings", settings))
        self.enterContext(patch.object(main.app, "state", MagicMock()))
        self.setup = self.enterContext(patch.object(main, "run_backend_setup"))
        self.engine = self.enterContext(patch.object(main, "engine"))
        self.engine.dialect.name = "postgresql"
        self.conn = self.engine.begin.return_value.__enter__.return_value

    def tearDown(self):
        self.setup.assert_not_called()

    def test_staging_remains_staging_and_reads_only(self):
        main.startup()
        self.assertEqual(main.health()["env"], "staging")
        self.assertEqual(main.health()["backend_setup_status"], "ready")
        sql = [str(call.args[0]) for call in self.conn.execute.call_args_list]
        self.assertEqual(sql[0], "SET TRANSACTION READ ONLY")
        self.assertTrue(all(s.startswith(("SELECT", "SET")) for s in sql))

    def test_production_requires_both_credentials(self):
        self.start.app_env = "production"
        for field in ("superadmin_email", "superadmin_password"):
            with self.subTest(field=field), patch.object(self.start, field, None):
                with self.assertRaises(RuntimeError):
                    main.startup()
                self.engine.begin.assert_not_called()
        main.startup()
        self.assertEqual(main.health()["backend_setup_status"], "ready")

    def test_staging_verifies_active_admin_without_bootstrap(self):
        self.start.superadmin_password = None
        for email in (None, "admin@example.invalid"):
            with self.subTest(configured=email is not None):
                self.start.superadmin_email = email
                main.startup()
                query = str(self.conn.execute.call_args.args[0])
                self.assertIn("users.active IS true", query)
                self.assertIn("users.role =", query)
                self.assertEqual("lower(users.email)" in query, email is not None)
                self.assertEqual(main.health()["backend_setup_status"], "ready")
                with patch.object(self.conn.execute.return_value, "scalar_one_or_none", return_value=None):
                    with self.assertRaises(RuntimeError):
                        main.startup()
                    self.assertEqual(main.health()["backend_setup_status"], "degraded")

    def test_blank_configured_staging_email_fails_closed(self):
        self.start.superadmin_email = " "
        with self.assertRaises(RuntimeError):
            main.startup()

    def test_invalid_security_never_reaches_database(self):
        for env in ("production", "staging"):
            with self.subTest(env=env):
                self.start.app_env = env
                self.start.jwt_secret = "short"
                with self.assertRaises(RuntimeError):
                    main.startup()
                self.assertEqual(main.health()["backend_setup_status"], "degraded")
                self.engine.begin.assert_not_called()

    def test_missing_privilege_stops_startup(self):
        self.conn.scalar.return_value = False
        with self.assertRaises(RuntimeError):
            main.startup()
        self.assertEqual(main.health()["backend_setup_status"], "degraded")
