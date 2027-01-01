"""Additional unit tests for utility functions in src/utility.py."""

import os
from typing import Any
from unittest.mock import MagicMock, mock_open, patch

import pytest

from src.utility import (
    Registry,
    create_db_uri,
    dotset,
    env2dict,
    get_connection_uri,
    import_sub_modules,
    normalize_text,
    recursive_filter_dict,
    recursive_update,
    replace_env_vars,
    resolve_specification,
)

# pylint: disable=redefined-outer-name, unused-argument, unused-variable, no-member


class TestNormalizeText:
    """Tests for normalize_text function."""

    def test_normalize_basic_text(self):
        """Test normalizing basic ASCII text."""
        result = normalize_text("Hello World")
        assert result == "hello world"

    def test_normalize_empty_string(self):
        """Test normalizing empty string."""
        result = normalize_text("")
        assert result == ""

    def test_normalize_none_returns_empty(self):
        """Test that None returns empty string."""
        result = normalize_text(None)  # type: ignore
        assert result == ""

    def test_normalize_removes_accents(self):
        """Test that accents are removed."""
        result = normalize_text("Café")
        assert result == "cafe"

        result = normalize_text("Naïve")
        assert result == "naive"

    def test_normalize_german_umlauts(self):
        """Test German umlauts are normalized."""
        result = normalize_text("Über")
        assert result == "uber"

        result = normalize_text("Schön")
        assert result == "schon"

    def test_normalize_scandinavian_characters(self):
        """Test Scandinavian characters."""
        result = normalize_text("Åsa")
        assert result == "asa"

        # Note: Ø is not fully decomposable using NFD, so it remains as ø
        result = normalize_text("Øresund")
        assert result == "øresund"

    def test_normalize_spanish_accents(self):
        """Test Spanish accented characters."""
        result = normalize_text("Señor")
        assert result == "senor"

        result = normalize_text("Niño")
        assert result == "nino"

    def test_normalize_french_accents(self):
        """Test French accented characters."""
        result = normalize_text("Élève")
        assert result == "eleve"

        result = normalize_text("Hôtel")
        assert result == "hotel"

    def test_normalize_mixed_case_and_accents(self):
        """Test mixed case with accents."""
        result = normalize_text("CAFÉ")
        assert result == "cafe"

        result = normalize_text("ÉlÈvE")
        assert result == "eleve"

    def test_normalize_preserves_spaces(self):
        """Test that spaces are preserved."""
        result = normalize_text("Hello World Test")
        assert result == "hello world test"

    def test_normalize_preserves_numbers(self):
        """Test that numbers are preserved."""
        result = normalize_text("Test123")
        assert result == "test123"

    def test_normalize_preserves_special_chars(self):
        """Test that special characters are preserved."""
        result = normalize_text("Test-Name_2024")
        assert result == "test-name_2024"


class TestRecursiveUpdate:
    """Tests for recursive_update function."""

    def test_basic_update(self):
        """Test basic dictionary update."""
        d1 = {"a": 1, "b": 2}
        d2 = {"b": 3, "c": 4}

        result = recursive_update(d1, d2)

        assert result == {"a": 1, "b": 3, "c": 4}
        assert result is d1  # Should modify in place

    def test_nested_dict_update(self):
        """Test updating nested dictionaries."""
        d1 = {"a": {"x": 1, "y": 2}, "b": 3}
        d2 = {"a": {"y": 20, "z": 30}}

        result = recursive_update(d1, d2)

        assert result == {"a": {"x": 1, "y": 20, "z": 30}, "b": 3}

    def test_deep_nested_update(self):
        """Test deeply nested dictionary update."""
        d1 = {"level1": {"level2": {"level3": {"value": 1}}}}
        d2 = {"level1": {"level2": {"level3": {"value": 2, "new": 3}}}}

        result = recursive_update(d1, d2)

        assert result["level1"]["level2"]["level3"]["value"] == 2
        assert result["level1"]["level2"]["level3"]["new"] == 3

    def test_update_with_non_dict_values(self):
        """Test update when values are not dicts."""
        d1 = {"a": {"x": 1}, "b": [1, 2, 3]}
        d2 = {"a": {"x": 2}, "b": [4, 5, 6]}

        result = recursive_update(d1, d2)

        # Non-dict values should be replaced, not merged
        assert result["b"] == [4, 5, 6]

    def test_empty_dict_update(self):
        """Test updating with empty dictionary."""
        d1 = {"a": 1, "b": 2}
        d2 = {}

        result = recursive_update(d1, d2)

        assert result == {"a": 1, "b": 2}

    def test_update_empty_dict(self):
        """Test updating empty dictionary."""
        d1 = {}
        d2 = {"a": 1, "b": 2}

        result = recursive_update(d1, d2)

        assert result == {"a": 1, "b": 2}


class TestRecursiveFilterDict:
    """Tests for recursive_filter_dict function."""

    def test_exclude_mode_basic(self):
        """Test basic exclude mode filtering."""
        data = {"a": 1, "b": 2, "c": 3}
        filter_keys = {"b"}

        result = recursive_filter_dict(data, filter_keys, filter_mode="exclude")

        assert result == {"a": 1, "c": 3}

    def test_keep_mode_basic(self):
        """Test basic keep mode filtering."""
        data = {"a": 1, "b": 2, "c": 3}
        filter_keys = {"a", "c"}

        result = recursive_filter_dict(data, filter_keys, filter_mode="keep")

        assert result == {"a": 1, "c": 3}

    def test_exclude_mode_nested(self):
        """Test exclude mode with nested dicts."""
        data = {"a": {"x": 1, "y": 2}, "b": {"x": 3, "z": 4}}
        filter_keys = {"y", "z"}

        result = recursive_filter_dict(data, filter_keys, filter_mode="exclude")

        assert result == {"a": {"x": 1}, "b": {"x": 3}}

    def test_keep_mode_nested(self):
        """Test keep mode with nested dicts."""
        data = {"a": {"x": 1, "y": 2}, "b": {"x": 3, "z": 4}}
        filter_keys = {"x", "a", "b"}  # Need to keep top-level keys too

        result = recursive_filter_dict(data, filter_keys, filter_mode="keep")

        assert result == {"a": {"x": 1}, "b": {"x": 3}}

    def test_non_dict_values_preserved(self):
        """Test that non-dict values are preserved."""
        data = {"a": [1, 2, 3], "b": "string", "c": 42}
        filter_keys = {"b"}

        result = recursive_filter_dict(data, filter_keys, filter_mode="exclude")

        assert result == {"a": [1, 2, 3], "c": 42}

    def test_deeply_nested_filtering(self):
        """Test filtering deeply nested structures."""
        data = {"level1": {"level2": {"level3": {"keep": 1, "remove": 2}}}}
        filter_keys = {"remove"}

        result = recursive_filter_dict(data, filter_keys, filter_mode="exclude")

        assert result == {"level1": {"level2": {"level3": {"keep": 1}}}}


class TestDotset:
    """Tests for dotset function."""

    def test_basic_dotset(self):
        """Test basic dot notation set."""
        data = {}
        dotset(data, "a.b.c", 42)

        assert data == {"a": {"b": {"c": 42}}}

    def test_dotset_existing_path(self):
        """Test setting value in existing path."""
        data = {"a": {"b": {"c": 1}}}
        dotset(data, "a.b.c", 2)

        assert data["a"]["b"]["c"] == 2

    def test_dotset_partial_path_exists(self):
        """Test setting when partial path exists."""
        data = {"a": {"x": 1}}
        dotset(data, "a.b.c", 42)

        assert data == {"a": {"x": 1, "b": {"c": 42}}}

    def test_dotset_with_colon_notation(self):
        """Test colon notation is converted to dots."""
        data = {}
        dotset(data, "a:b:c", 42)

        assert data == {"a": {"b": {"c": 42}}}

    def test_dotset_single_key(self):
        """Test setting single key."""
        data = {}
        dotset(data, "key", "value")

        assert data == {"key": "value"}

    def test_dotset_returns_dict(self):
        """Test that dotset returns the modified dict."""
        data = {}
        result = dotset(data, "a.b", 1)

        assert result is data
        assert result == {"a": {"b": 1}}

    def test_dotset_empty_path_segments(self):
        """Test that empty path segments are skipped."""
        data = {}
        dotset(data, "a..b", 42)

        assert data == {"a": {"b": 42}}


class TestEnv2dict:
    """Tests for env2dict function."""

    def test_env2dict_basic(self):
        """Test basic environment variable loading."""
        with patch.dict(os.environ, {"TEST_DB_HOST": "localhost", "TEST_DB_PORT": "5432"}):
            result = env2dict("TEST", lower_key=True)

            assert "db" in result
            assert result["db"]["host"] == "localhost"  # type: ignore
            assert result["db"]["port"] == "5432"  # type: ignore

    def test_env2dict_no_prefix_match(self):
        """Test when no environment variables match prefix."""
        with patch.dict(os.environ, {"OTHER_VAR": "value"}, clear=True):
            result = env2dict("TEST", lower_key=True)

            assert result == {}

    def test_env2dict_case_insensitive(self):
        """Test case insensitive prefix matching."""
        with patch.dict(os.environ, {"TEST_VAR": "value"}):
            result = env2dict("test", lower_key=True)

            assert "var" in result
            assert result["var"] == "value"

    def test_env2dict_without_lowercase(self):
        """Test without lowercasing keys."""
        with patch.dict(os.environ, {"TEST_DB_HOST": "localhost"}):
            result = env2dict("TEST", lower_key=False)

            assert "DB" in result

    def test_env2dict_existing_dict(self):
        """Test adding to existing dict."""
        existing = {"existing": "value"}
        with patch.dict(os.environ, {"TEST_NEW": "data"}):
            result = env2dict("TEST", data=existing, lower_key=True)

            assert result["existing"] == "value"
            assert result["new"] == "data"
            assert result is existing

    def test_env2dict_empty_prefix(self):
        """Test with empty prefix returns empty dict."""
        result = env2dict("", lower_key=True)
        assert result == {}

    def test_env2dict_nested_paths(self):
        """Test that underscores create nested paths."""
        with patch.dict(os.environ, {"XYZ_A_B_C": "localhost"}):
            result = env2dict("XYZ", lower_key=True)

            assert result == {"a": {"b": {"c": "localhost"}}}


class TestReplaceEnvVars:
    """Tests for replace_env_vars function."""

    def test_replace_env_var_whole_string(self):
        """Test replacing environment variable when it's the whole string."""
        with patch.dict(os.environ, {"TEST_VAR": "replaced_value"}):
            result: str = replace_env_vars("${TEST_VAR}")
            assert result == "replaced_value"

    def test_replace_env_var_in_middle_of_string(self):
        """Test replacing environment variable in the middle of a string."""
        with patch.dict(os.environ, {"MY_VAR": "value"}):
            result = replace_env_vars("path/to/${MY_VAR}/file")
            assert result == "path/to/value/file"

    def test_replace_multiple_env_vars_in_string(self):
        """Test replacing multiple environment variables in one string."""
        with patch.dict(os.environ, {"VAR1": "first", "VAR2": "second"}):
            result = replace_env_vars("${VAR1}/middle/${VAR2}")
            assert result == "first/middle/second"

    def test_replace_adjacent_env_vars(self):
        """Test replacing adjacent environment variables."""
        with patch.dict(os.environ, {"A": "hello", "B": "world"}):
            result = replace_env_vars("${A}${B}")
            assert result == "helloworld"

    def test_replace_env_var_with_prefix_flexible_mode(self):
        """Test replacing with prefix when try_without_prefix=True (default)."""
        with patch.dict(os.environ, {"PREFIX_VAR": "value"}):
            # Should try VAR first, then PREFIX_VAR
            result = replace_env_vars("${VAR}", env_prefix="PREFIX")
            assert result == "value"

    def test_replace_env_var_with_prefix_strict_mode(self):
        """Test replacing with prefix when try_without_prefix=False."""
        with patch.dict(os.environ, {"PREFIX_VAR": "value", "VAR": "wrong"}):
            # Should ONLY accept PREFIX_VAR, not bare VAR
            result = replace_env_vars("${VAR}", env_prefix="PREFIX", try_without_prefix=False)
            assert result == "value"

            # Bare VAR should not be accepted even though it exists
            assert os.environ.get("VAR") == "wrong"  # Verify VAR exists
            result = replace_env_vars("${VAR}", env_prefix="PREFIX", try_without_prefix=False)
            assert result == "value"  # Should use PREFIX_VAR, not VAR

    def test_prefix_strict_mode_rejects_bare_vars(self):
        """Test that strict prefix mode rejects bare environment variables."""
        with patch.dict(os.environ, {"BARE_VAR": "should_not_use"}):
            # With strict mode, should NOT use BARE_VAR when prefix is set
            result = replace_env_vars("${BARE_VAR}", env_prefix="APP", try_without_prefix=False)
            assert result == ""  # Should be empty since APP_BARE_VAR doesn't exist

    def test_prefix_flexible_mode_accepts_bare_vars(self):
        """Test that flexible prefix mode accepts bare environment variables."""
        with patch.dict(os.environ, {"BARE_VAR": "value"}):
            # With flexible mode (default), should use BARE_VAR
            result = replace_env_vars("${BARE_VAR}", env_prefix="APP", try_without_prefix=True)
            assert result == "value"

    def test_prefix_flexible_tries_prefixed_first(self):
        """Test that flexible mode prefers exact match over prefixed."""
        with patch.dict(os.environ, {"VAR": "exact", "APP_VAR": "prefixed"}):
            # Should try VAR first (exact match)
            result = replace_env_vars("${VAR}", env_prefix="APP", try_without_prefix=True)
            assert result == "exact"

    def test_prefix_flexible_falls_back_to_prefixed(self):
        """Test that flexible mode falls back to prefixed version."""
        with patch.dict(os.environ, {"APP_VAR": "prefixed"}):
            # VAR doesn't exist, should try APP_VAR
            result = replace_env_vars("${VAR}", env_prefix="APP", try_without_prefix=True)
            assert result == "prefixed"

    def test_prefix_flexible_tries_unprefixed_fallback(self):
        """Test that flexible mode tries unprefixed for prefixed vars."""
        with patch.dict(os.environ, {"VAR": "unprefixed"}):
            # APP_VAR doesn't exist, should try VAR when given APP_VAR
            result = replace_env_vars("${APP_VAR}", env_prefix="APP", try_without_prefix=True)
            assert result == "unprefixed"

    def test_no_prefix_ignores_prefix_settings(self):
        """Test that no prefix ignores try_without_prefix setting."""
        with patch.dict(os.environ, {"TEST_VAR": "value"}):
            result = replace_env_vars("${TEST_VAR}", env_prefix="", try_without_prefix=False)
            assert result == "value"

            result = replace_env_vars("${TEST_VAR}", env_prefix="", try_without_prefix=True)
            assert result == "value"

    def test_replace_in_dict(self):
        """Test replacing environment variables in dict."""
        with patch.dict(os.environ, {"DB_HOST": "localhost", "DB_PORT": "5432"}):
            data = {"host": "${DB_HOST}", "port": "${DB_PORT}", "name": "testdb"}
            result = replace_env_vars(data)
            assert result == {"host": "localhost", "port": "5432", "name": "testdb"}

    def test_replace_in_nested_dict(self):
        """Test replacing in nested dict."""
        with patch.dict(os.environ, {"API_KEY": "secret123"}):
            data = {"config": {"api": {"key": "${API_KEY}"}}}
            result = replace_env_vars(data)
            assert result["config"]["api"]["key"] == "secret123"

    def test_replace_in_list(self):
        """Test replacing environment variables in list."""
        with patch.dict(os.environ, {"VAR1": "value1", "VAR2": "value2"}):
            data = ["${VAR1}", "${VAR2}", "static"]
            result = replace_env_vars(data)
            assert result == ["value1", "value2", "static"]

    def test_replace_mixed_structure(self):
        """Test replacing in mixed dict/list structure."""
        with patch.dict(os.environ, {"HOST": "localhost"}):
            data = {"servers": [{"host": "${HOST}", "port": 8080}]}
            result = replace_env_vars(data)
            assert result["servers"][0]["host"] == "localhost"

    def test_replace_in_paths_within_dict(self):
        """Test replacing environment variables in path strings within dict."""
        with patch.dict(os.environ, {"DATA_DIR": "data", "CONFIG_FILE": "config.yml"}):
            data = {
                "data_path": "/base/${DATA_DIR}/output",
                "config_path": "/etc/${CONFIG_FILE}",
            }
            result = replace_env_vars(data)
            assert result == {
                "data_path": "/base/data/output",
                "config_path": "/etc/config.yml",
            }

    def test_non_env_var_strings_unchanged(self):
        """Test that regular strings are not modified."""
        data = {"key": "normal_value", "another": "value${incomplete"}
        result = replace_env_vars(data)
        assert result == data

    def test_partial_env_var_syntax_unchanged(self):
        """Test that partial env var syntax is not replaced."""
        data = "${incomplete"
        result = replace_env_vars(data)
        assert result == "${incomplete"

    def test_missing_env_var_returns_empty(self):
        """Test that missing environment variables are replaced with empty string."""
        result = replace_env_vars("${NONEXISTENT_VAR}")
        assert result == ""

    def test_missing_env_var_in_path(self):
        """Test that missing environment variables in paths are replaced with empty."""
        result = replace_env_vars("path/${MISSING}/file")
        assert result == "path//file"

    def test_raise_if_unresolved_with_missing_var(self):
        """Test that raise_if_unresolved raises ValueError for missing env vars."""
        with pytest.raises(ValueError, match="Unresolved environment variables.*MISSING_VAR"):
            replace_env_vars("${MISSING_VAR}", raise_if_unresolved=True)

    def test_raise_if_unresolved_with_multiple_missing_vars(self):
        """Test that raise_if_unresolved reports all missing variables."""
        with pytest.raises(ValueError, match="Unresolved environment variables.*MISSING1.*MISSING2"):
            replace_env_vars("${MISSING1}/path/${MISSING2}", raise_if_unresolved=True)

    def test_raise_if_unresolved_in_path(self):
        """Test that raise_if_unresolved raises for missing vars in paths."""
        with pytest.raises(ValueError, match="Unresolved environment variables.*NONEXISTENT"):
            replace_env_vars("/path/to/${NONEXISTENT}/file", raise_if_unresolved=True)

    def test_raise_if_unresolved_with_resolved_vars(self):
        """Test that raise_if_unresolved doesn't raise when all vars are resolved."""
        with patch.dict(os.environ, {"RESOLVED_VAR": "value"}):
            result = replace_env_vars("${RESOLVED_VAR}/file", raise_if_unresolved=True)
            assert result == "value/file"

    def test_raise_if_unresolved_in_dict(self):
        """Test that raise_if_unresolved works with dict structures."""
        with pytest.raises(ValueError, match="Unresolved environment variables.*MISSING"):
            replace_env_vars({"path": "${MISSING}/file"}, raise_if_unresolved=True)

    def test_allowed_vars_expands_only_approved(self):
        """An approved variable expands; an unapproved one does not."""
        with patch.dict(os.environ, {"APPROVED": "yes", "SECRET": "leak"}):
            allowed = frozenset({"APPROVED"})
            result = replace_env_vars("${APPROVED}-${SECRET}", allowed_vars=allowed)
            assert result == "yes-"

    def test_allowed_vars_none_expands_everything(self):
        """With no approved list, every variable expands (trusted internal callers)."""
        with patch.dict(os.environ, {"ANY": "value"}):
            result = replace_env_vars("${ANY}", allowed_vars=None)
            assert result == "value"

    def test_allowed_vars_empty_blocks_all(self):
        """An empty approved list blocks every variable."""
        with patch.dict(os.environ, {"ANY": "value"}):
            result = replace_env_vars("${ANY}", allowed_vars=frozenset())
            assert result == ""

    def test_allowed_vars_respects_prefix(self):
        """An approved bare name still resolves through the prefix fallback."""
        with patch.dict(os.environ, {"APP_DATA_DIR": "/data"}):
            result = replace_env_vars("${DATA_DIR}", env_prefix="APP", allowed_vars=frozenset({"DATA_DIR"}))
            assert result == "/data"

    def test_allowed_vars_unapproved_raises_when_unresolved(self):
        """An unapproved variable is treated as unresolved under raise_if_unresolved."""
        with patch.dict(os.environ, {"SECRET": "leak"}):
            with pytest.raises(ValueError, match="Unresolved environment variables.*SECRET"):
                replace_env_vars("${SECRET}", allowed_vars=frozenset({"OTHER"}), raise_if_unresolved=True)

    def test_allowed_vars_recurses_into_structures(self):
        """The approved-list gate applies inside nested dicts and lists."""
        with patch.dict(os.environ, {"OK": "yes", "NO": "leak"}):
            data = {"a": "${OK}", "b": ["${NO}", "${OK}"]}
            result = replace_env_vars(data, allowed_vars=frozenset({"OK"}))
            assert result == {"a": "yes", "b": ["", "yes"]}

    def test_raise_if_unresolved_in_nested_dict(self):
        """Test that raise_if_unresolved works with nested dict structures."""
        with pytest.raises(ValueError, match="Unresolved environment variables.*MISSING"):
            replace_env_vars({"outer": {"inner": "${MISSING}"}}, raise_if_unresolved=True)

    def test_raise_if_unresolved_false_allows_missing(self):
        """Test that raise_if_unresolved=False (default) allows missing vars."""
        result = replace_env_vars("${MISSING}", raise_if_unresolved=False)
        assert result == ""


class TestImportSubModules:
    """Tests for import_sub_modules function."""

    def test_imports_in_name_order(self, tmp_path):
        """The file system lists files in any order. Registries keep the order of import, so it must not vary."""
        with (
            patch("src.utility.os.listdir", return_value=["b.py", "notes.txt", "c.py", "__init__.py", "a.py"]),
            patch("src.utility.importlib.import_module") as import_module,
        ):
            import_sub_modules("package", str(tmp_path))

        assert [call.args[0] for call in import_module.call_args_list] == ["package.a", "package.b", "package.c"]


class TestRegistry:
    """Tests for Registry class."""

    def test_registry_register_with_string_key(self):
        """Test registering with string key."""

        class TestRegistry(Registry):
            items: dict[str, Any] = {}

        @TestRegistry.register(key="test_key")
        class TestClass:
            pass

        assert "test_key" in TestRegistry.items
        assert TestRegistry.items["test_key"] == TestClass

    def test_registry_register_with_list_keys(self):
        """Test registering with multiple keys."""

        class TestRegistry(Registry):
            items: dict[str, Any] = {}

        @TestRegistry.register(key=["key1", "key2", "key3"])
        class TestClass:
            pass

        assert "key1" in TestRegistry.items
        assert "key2" in TestRegistry.items
        assert "key3" in TestRegistry.items
        assert TestRegistry.items["key1"] == TestClass

    def test_registry_get(self):
        """Test getting registered item."""

        class TestRegistry(Registry):
            items: dict[str, Any] = {}

        @TestRegistry.register(key="fetch_me")
        class TestClass:
            value = 42

        retrieved = TestRegistry.get("fetch_me")
        assert retrieved.value == 42

    def test_registry_get_raises_for_unknown_key(self):
        """Test that get raises KeyError for unknown key."""

        class TestRegistry(Registry):
            items: dict[str, Any] = {}

        with pytest.raises(KeyError, match="preprocessor .* is not registered"):
            TestRegistry.get("nonexistent")

    def test_registry_is_registered(self):
        """Test is_registered method."""

        class TestRegistry(Registry):
            items: dict[str, Any] = {}

        @TestRegistry.register(key="exists")
        class TestClass:
            pass

        assert TestRegistry.is_registered("exists") is True
        assert TestRegistry.is_registered("does_not_exist") is False

    def test_registry_raises_on_duplicate_key(self):
        """Test that duplicate key raises KeyError."""

        class TestRegistry(Registry):
            items: dict[str, Any] = {}

        @TestRegistry.register(key="duplicate")
        class TestClass1:
            pass

        with pytest.raises(KeyError, match="Overriding existing registration"):

            @TestRegistry.register(key="duplicate")
            class TestClass2:
                pass

    def test_registry_key_property_added(self):
        """Test that _registry_key property is added to class."""

        class TestRegistry(Registry):
            items: dict[str, Any] = {}

        @TestRegistry.register(key="test")
        class TestClass:
            pass

        instance = TestClass()
        assert instance.key == "test"


class TestCreateDbUri:
    """Tests for create_db_uri function."""

    def test_create_db_uri_basic(self):
        """Test creating basic database URI."""
        uri = create_db_uri(host="localhost", port=5432, user="testuser", dbname="testdb")

        assert uri == "postgresql+psycopg://testuser@localhost:5432/testdb"

    def test_create_db_uri_custom_driver(self):
        """Test creating URI with custom driver."""
        uri = create_db_uri(host="localhost", port=3306, user="root", dbname="mydb", driver="mysql+pymysql")

        assert uri == "mysql+pymysql://root@localhost:3306/mydb"

    def test_create_db_uri_port_as_string(self):
        """Test that port can be provided as string."""
        uri = create_db_uri(host="db.example.com", port="5433", user="admin", dbname="proddb")

        assert uri == "postgresql+psycopg://admin@db.example.com:5433/proddb"

    def test_create_db_uri_different_hosts(self):
        """Test URIs with different host names."""
        uri1 = create_db_uri(host="127.0.0.1", port=5432, user="user", dbname="db1")
        uri2 = create_db_uri(host="remote.server.com", port=5432, user="user", dbname="db2")

        assert "127.0.0.1" in uri1
        assert "remote.server.com" in uri2

    @pytest.mark.parametrize(
        ("name", "value"),
        [
            ("dbname", "sead?hostaddr=127.0.0.1"),
            ("dbname", "sead&passfile=x"),
            ("dbname", "sead#x"),
            ("dbname", "a/b"),
            ("dbname", "a%3Fhostaddr"),
            ("dbname", "sead hostaddr=127.0.0.1"),
            ("dbname", ""),
            ("dbname", "sead\n"),
            ("user", "admin@other.example.org"),
            ("user", "admin:secret"),
            ("user", "admin?hostaddr=127.0.0.1"),
            ("host", "db.example.org/other"),
            ("host", "db.example.org?hostaddr=127.0.0.1"),
            ("host", "a.example.org,b.example.org"),
            ("host", "user@db.example.org"),
            ("host", ""),
            ("port", "5432/sead?hostaddr=127.0.0.1"),
            ("port", 0),
            ("port", 65536),
            ("port", "abc"),
            ("driver", "postgresql+psycopg://x@other.example.org/db?hostaddr=127.0.0.1#"),
            ("driver", "postgresql psycopg"),
        ],
    )
    def test_create_db_uri_refuses_invalid_values(self, name: str, value: Any):
        """A value outside its allowed set is refused, and the error does not repeat it."""
        options: dict[str, Any] = {"host": "db.example.org", "port": 5432, "user": "reader", "dbname": "sead", name: value}

        with pytest.raises(ValueError, match=f"Invalid database connection value: {name}") as error:
            create_db_uri(**options)

        if str(value).strip():
            assert str(value) not in str(error.value)

    def test_create_db_uri_accepts_ordinary_names(self):
        """Names with the allowed punctuation keep working."""
        uri = create_db_uri(host="db-1.internal_net.example.org", port="65535", user="sead_ro.v2", dbname="sead_staging-2026$")

        assert uri == "postgresql+psycopg://sead_ro.v2@db-1.internal_net.example.org:65535/sead_staging-2026$"


class TestResolveSpecification:
    """Tests for resolve_specification function."""

    def test_resolve_specification_dict(self):
        """Test resolving specification when already a dict."""
        spec = {"key": "test", "id_field": "id", "label_field": "name"}

        result = resolve_specification(spec)

        assert result == spec
        assert result is spec

    def test_resolve_specification_none(self):
        """Test resolving None returns default specification."""
        result = resolve_specification(None)

        assert result["key"] == "unknown"
        assert result["id_field"] == "id"
        assert result["label_field"] == "name"
        assert result["properties"] == []

    def test_resolve_specification_string_resource(self):
        """Test resolving string resource key."""
        mock_yaml_data = {"key": "loaded", "id_field": "resource_id"}

        with patch("builtins.open", mock_open(read_data="key: loaded\nid_field: resource_id")):
            with patch("yaml.safe_load", return_value=mock_yaml_data):
                with patch("os.path.exists", return_value=True):
                    result = resolve_specification("resource_key")

                    assert result == mock_yaml_data

    def test_resolve_specification_string_not_found(self):
        """Test resolving non-existent resource returns None."""
        with patch("os.path.exists", return_value=False):
            result = resolve_specification("nonexistent")

            # When resource is not found, load_resource_yaml returns None
            # which then gets passed through resolve_specification's None branch
            assert result is None or result["key"] == "unknown"


class TestGetConnectionUri:
    """Tests for get_connection_uri function (requires mock connection)."""

    def test_get_connection_uri(self):
        """Test getting connection URI from connection object."""
        # Mock a psycopg connection
        mock_conn = MagicMock()
        mock_conn.get_dsn_parameters.return_value = {
            "user": "testuser",
            "host": "localhost",
            "port": "5432",
            "dbname": "testdb",
        }

        uri = get_connection_uri(mock_conn)

        assert uri == "postgresql://testuser@localhost:5432/testdb"

    def test_get_connection_uri_different_values(self):
        """Test with different connection parameters."""
        mock_conn = MagicMock()
        mock_conn.get_dsn_parameters.return_value = {
            "user": "admin",
            "host": "db.example.com",
            "port": "5433",
            "dbname": "production",
        }

        uri: str = get_connection_uri(mock_conn)

        assert uri == "postgresql://admin@db.example.com:5433/production"
