"""Testes para configuracao, logging e excecoes de nucleo."""

from pathlib import Path
import unittest

from kids_agents.core.config import AppConfig, load_config
from kids_agents.core.exceptions import ConfigurationError
from kids_agents.core.logging_config import configure_logging


class TestConfigAndLogging(unittest.TestCase):
    def test_load_config_defaults(self) -> None:
        config = load_config({})
        self.assertEqual(config.app_env, "development")
        self.assertEqual(config.log_level, "INFO")
        self.assertEqual(config.target_country, "US")
        self.assertEqual(config.target_language, "en-US")
        self.assertEqual(config.target_age_min, 2)
        self.assertEqual(config.target_age_max, 5)
        self.assertEqual(config.reports_dir, Path("data/reports"))
        self.assertFalse(config.has_youtube_api_key)
        self.assertFalse(config.has_ai_api_key)
        self.assertEqual(config.search_max_calls_per_run, 20)
        self.assertEqual(config.search_daily_call_limit, 80)
        self.assertEqual(config.youtube_max_general_quota_per_run, 500)
        self.assertEqual(config.youtube_daily_general_quota_limit, 2000)
        self.assertEqual(config.youtube_search_cache_ttl_seconds, 86_400)
        self.assertEqual(config.youtube_videos_cache_ttl_seconds, 43_200)
        self.assertEqual(config.youtube_channels_cache_ttl_seconds, 259_200)

    def test_load_config_custom_env_and_secret_redaction(self) -> None:
        config = load_config(
            {
                "APP_ENV": "staging",
                "LOG_LEVEL": "debug",
                "TARGET_COUNTRY": "us",
                "TARGET_LANGUAGE": "en-US",
                "TARGET_AGE_MIN": "3",
                "TARGET_AGE_MAX": "6",
                "REPORTS_DIR": "tmp/out",
                "YOUTUBE_API_KEY": "secret-yt-value",
                "AI_API_KEY": "   ",
                "SEARCH_MAX_CALLS_PER_RUN": "10",
                "SEARCH_DAILY_CALL_LIMIT": "50",
                "YOUTUBE_MAX_GENERAL_QUOTA_PER_RUN": "200",
                "YOUTUBE_DAILY_GENERAL_QUOTA_LIMIT": "1000",
            }
        )
        self.assertEqual(config.search_max_calls_per_run, 10)
        self.assertEqual(config.search_daily_call_limit, 50)
        self.assertEqual(config.youtube_max_general_quota_per_run, 200)
        self.assertEqual(config.youtube_daily_general_quota_limit, 1000)
        self.assertEqual(config.app_env, "staging")
        self.assertEqual(config.log_level, "DEBUG")
        self.assertEqual(config.target_country, "US")
        self.assertEqual(config.target_age_min, 3)
        self.assertEqual(config.target_age_max, 6)
        self.assertEqual(config.reports_dir, Path("tmp/out"))
        self.assertTrue(config.has_youtube_api_key)
        self.assertFalse(config.has_ai_api_key)
        self.assertNotIn("secret-yt-value", repr(config))
        self.assertIn("<set>", repr(config))

    def test_load_config_invalid_values(self) -> None:
        with self.assertRaises(ConfigurationError):
            load_config({"LOG_LEVEL": "VERBOSE"})
        with self.assertRaises(ConfigurationError):
            load_config({"TARGET_COUNTRY": "USA"})
        with self.assertRaises(ConfigurationError):
            load_config({"TARGET_AGE_MIN": "6", "TARGET_AGE_MAX": "3"})
        with self.assertRaises(ConfigurationError):
            load_config({"TARGET_AGE_MIN": "not-an-int"})
        with self.assertRaises(ConfigurationError):
            AppConfig(target_language="   ")

    def test_configure_logging_valid_and_invalid(self) -> None:
        logger = configure_logging("WARNING", force=True)
        self.assertEqual(logger.name, "kids_agents")
        with self.assertRaises(ValueError):
            configure_logging("TRACE")


if __name__ == "__main__":
    unittest.main()
