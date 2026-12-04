"""
Copyright 2020 Inmanta

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.

Contact: code@inmanta.com
"""

import os
import uuid


def test_removed_option_environment_variable_warning(testdir, monkeypatch):
    """
    A warning is shown when the environment variable of a removed option is set.
    """
    testdir.copy_example("testmodulev2")
    monkeypatch.setenv("INMANTA_MODULE_REPO", "package:https://example.com/simple")

    result = testdir.runpytest("--collect-only")

    assert (
        "The INMANTA_MODULE_REPO environment variable is set, but pytest-inmanta ignores it."
        " Use --pip-index-url or PIP_INDEX_URL to set the package indexes."
    ) in result.stdout.str()


def test_removed_option_environment_variable_warning_without_hint(testdir, monkeypatch):
    """
    The warning for the environment variable of a removed option without a replacement only says that it is ignored.
    """
    testdir.copy_example("testmodulev2")
    monkeypatch.setenv("INMANTA_USE_MODULE_IN_PLACE", "true")

    result = testdir.runpytest("--collect-only")

    result.stdout.re_match_lines(
        [
            r".*The INMANTA_USE_MODULE_IN_PLACE environment variable is set, but pytest-inmanta ignores it\.$",
        ]
    )


def test_removed_no_load_plugins_option(testdir, monkeypatch):
    """
    The --no_load_plugins option is rejected, and its environment variable is ignored with a warning.
    """
    testdir.copy_example("testmodulev2")

    result = testdir.runpytest("--collect-only", "--no_load_plugins")
    assert "unrecognized arguments: --no_load_plugins" in result.stderr.str()

    monkeypatch.setenv("INMANTA_TEST_NO_LOAD_PLUGINS", "true")
    result = testdir.runpytest("--collect-only")
    assert (
        "The INMANTA_TEST_NO_LOAD_PLUGINS environment variable is set, but pytest-inmanta ignores it."
        " Use --no-load-plugins or INMANTA_NO_LOAD_PLUGINS=true to not load plugins."
    ) in result.stdout.str()


def test_removed_pip_index_url_environment_variable(testdir, monkeypatch):
    """
    INMANTA_PIP_INDEX_URL is ignored with a warning that points to PIP_INDEX_URL.
    """
    testdir.copy_example("testmodulev2")
    monkeypatch.setenv("INMANTA_PIP_INDEX_URL", "https://example.com/simple")

    result = testdir.runpytest("--collect-only")

    assert (
        "The INMANTA_PIP_INDEX_URL environment variable is set, but pytest-inmanta ignores it."
        " Use --pip-index-url or PIP_INDEX_URL to set the package indexes."
    ) in result.stdout.str()


def test_not_existing_venv_option(testdir, tmpdir):
    testdir.copy_example("testmodule")
    venv_path = os.path.join(tmpdir, str(uuid.uuid4()))

    result = testdir.runpytest("tests/test_resource_run.py", "--venv", venv_path)

    result.assert_outcomes(errors=1)
    assert f"Specified venv {venv_path} does not exist" in "\n".join(result.outlines)


def test_legacy_option_and_environment_variable(testdir, monkeypatch):
    """
    Other pytest plugins use the legacy and legacy_environment_variable parameters of a TestParameter to migrate an
    option: the old option and environment variable keep working, with a deprecation warning.
    """
    testdir.makeconftest("""
from pytest_inmanta.test_parameter import BooleanTestParameter, ListTestParameter

old_flag = BooleanTestParameter(argument="--old_flag", environment_variable="OLD_FLAG", usage="Old flag.")
new_flag = BooleanTestParameter(
    argument="--new-flag", environment_variable="NEW_FLAG", usage="New flag.", key="new_flag", legacy=old_flag
)
ListTestParameter(
    argument="--new-list",
    environment_variable="NEW_LIST",
    usage="New list.",
    key="new_list",
    legacy_environment_variable="OLD_LIST",
)
BooleanTestParameter(
    argument="--other-flag",
    environment_variable="OTHER_FLAG",
    usage="Other flag.",
    key="other_flag",
    legacy_environment_variable="OLD_OTHER_FLAG",
)
""")
    testdir.makepyfile("""
from pytest_inmanta import test_parameter


def test_values(request, caplog):
    registry = test_parameter.TestParameterRegistry
    assert registry.test_parameter("new_flag").resolve(request.config) is True
    assert registry.test_parameter("new_list").resolve(request.config) == ["a", "b"]
    assert registry.test_parameter("other_flag").resolve(request.config) is True
    assert "The usage of --old_flag is deprecated, use --new-flag instead" in caplog.messages
    assert "The usage of OLD_LIST is deprecated, use NEW_LIST instead" in caplog.messages
    assert "The usage of OLD_OTHER_FLAG is deprecated, use OTHER_FLAG instead" in caplog.messages
""")
    monkeypatch.setenv("OLD_LIST", "a b")
    monkeypatch.setenv("OLD_OTHER_FLAG", "true")

    # In a subprocess, because the options defined in the conftest stay registered for the rest of the process
    result = testdir.runpytest_subprocess("--old_flag")

    result.assert_outcomes(passed=1)
