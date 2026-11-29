# ruff: noqa: I001
import unittest

from cii.config import ConfigurationError, Settings


BASE_ENV = {
    "CII_SEC_USER_AGENT_ORG": "Chemical Industries Intelligence (CII)",
    "CII_SEC_USER_AGENT_EMAIL": "cii-test@example.com",
}


class SettingsTests(unittest.TestCase):
    def test_loads_safe_defaults_and_provider_contracts(self) -> None:
        settings = Settings.from_env(BASE_ENV)

        self.assertEqual(settings.environment, "local")
        self.assertEqual(settings.iit_model, "Qwen/Qwen3-8B")
        self.assertEqual(settings.qdrant_dense_model, "BAAI/bge-small-en-v1.5")
        self.assertEqual(settings.qdrant_dense_dimensions, 384)
        self.assertEqual(settings.qdrant_lexical_mode, "qdrant_fulltext_bm25")
        self.assertEqual(settings.sec_user_agent, "Chemical Industries Intelligence (CII) cii-test@example.com")
        self.assertEqual(settings.missing_iit_requirements(), (
            "CII_IIT_API_KEY",
            "CII_IIT_CA_BUNDLE_PATH",
        ))
        self.assertEqual(settings.missing_qdrant_requirements(), (
            "CII_QDRANT_URL",
            "CII_QDRANT_API_KEY",
        ))

    def test_accepts_provider_credentials_without_rendering_them(self) -> None:
        env = {
            **BASE_ENV,
            "CII_IIT_API_KEY": "iit-secret",
            "CII_IIT_CA_BUNDLE_PATH": "C:/certs/vm04-ca.crt",
            "CII_QDRANT_URL": "https://cluster.example.qdrant.io",
            "CII_QDRANT_API_KEY": "qdrant-secret",
        }
        settings = Settings.from_env(env)

        self.assertEqual(settings.missing_iit_requirements(), ())
        self.assertEqual(settings.missing_qdrant_requirements(), ())
        self.assertNotIn("iit-secret", repr(settings))
        self.assertNotIn("qdrant-secret", repr(settings))

    def test_requires_sec_user_agent_identity(self) -> None:
        with self.assertRaisesRegex(ConfigurationError, "CII_SEC_USER_AGENT_ORG"):
            Settings.from_env({"CII_SEC_USER_AGENT_EMAIL": "cii@example.com"})

    def test_rejects_invalid_sec_email(self) -> None:
        with self.assertRaisesRegex(ConfigurationError, "valid email"):
            Settings.from_env({
                "CII_SEC_USER_AGENT_ORG": "CII",
                "CII_SEC_USER_AGENT_EMAIL": "not-an-email",
            })

    def test_rejects_non_https_provider_urls(self) -> None:
        with self.assertRaisesRegex(ConfigurationError, "absolute HTTPS URL"):
            Settings.from_env({
                **BASE_ENV,
                "CII_QDRANT_URL": "http://cluster.example.qdrant.io",
            })

    def test_rejects_invalid_embedding_dimension(self) -> None:
        with self.assertRaisesRegex(ConfigurationError, "greater than zero"):
            Settings.from_env({**BASE_ENV, "CII_QDRANT_DENSE_DIMENSIONS": "0"})


if __name__ == "__main__":
    unittest.main()


def test_ingest_chunkers_and_inactive_filing_tracking_settings() -> None:
    base = {"CII_SEC_USER_AGENT_ORG": "Org", "CII_SEC_USER_AGENT_EMAIL": "ops@example.com"}
    default = Settings.from_env(base)
    assert default.ingest_chunker_ids == () and default.discovery_track_inactive_filings is True
    lean = Settings.from_env(
        {**base, "CII_INGEST_CHUNKERS": "c2_section_recursive_v1", "CII_DISCOVERY_TRACK_INACTIVE_FILINGS": "false"}
    )
    assert lean.ingest_chunker_ids == ("c2_section_recursive_v1",)
    assert lean.discovery_track_inactive_filings is False
    for bad in ("c1_fixed_window_v1", "c2_section_recursive_v1,c9_unknown"):
        try:
            Settings.from_env({**base, "CII_INGEST_CHUNKERS": bad})  # C2 is required; unknown refused
        except ConfigurationError:
            continue
        raise AssertionError(f"{bad!r} was accepted")
