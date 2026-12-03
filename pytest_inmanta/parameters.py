"""
Copyright 2022 Inmanta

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

from pytest_inmanta.test_parameter import (
    BooleanTestParameter,
    ListTestParameter,
    PathTestParameter,
)
from pytest_inmanta.test_parameter.optional_boolean_parameter import (
    OptionalBooleanTestParameter,
)

param_group = "pytest-inmanta"

inm_venv = PathTestParameter(
    argument="--venv",
    environment_variable="INMANTA_TEST_ENV",
    usage=(
        "Folder in which to place the virtual env for tests (will be shared by all tests). "
        "This options depends on symlink support. This does not work on all windows versions. "
        "On windows 10 you need to run pytest in an admin shell. "
        "Using a fixed virtual environment can speed up running the tests."
    ),
    group=param_group,
)


# TODO remove this in next major version bump
inm_no_strict_deps_check = BooleanTestParameter(
    argument="--no-strict-deps-check",
    environment_variable="INMANTA_NO_STRICT_DEPS_CHECKS",
    usage="[Deprecated] No effect",
    default=False,
    group=param_group,
)


pip_pre = OptionalBooleanTestParameter(
    argument="--pip-pre",
    environment_variable="PIP_PRE",
    usage=(
        "Allow installation of pre-release package by pip or not? (only for inmanta-core>=11, >=ISO7)"
    ),
    group=param_group,
    default=False,
)

pip_index_url = ListTestParameter(
    argument="--pip-index-url",
    environment_variable="PIP_INDEX_URL",
    legacy_environment_variable="INMANTA_PIP_INDEX_URL",
    usage=(
        "Pip index to install dependencies from. "
        "Can be specified multiple times to add multiple indexes. "
        "When set, it will overwrite the system index-url even if pip-use-system-config is set."
    ),
    group=param_group,
    default=[],
)

pip_use_system_config = BooleanTestParameter(
    argument="--pip-use-system-config",
    environment_variable="INMANTA_PIP_USE_SYSTEM_CONFIG",
    usage=(
        "Allow pytest-inmanta to use the system pip config or not? (only for inmanta-core>=11, >=ISO7)"
    ),
    group=param_group,
    default=False,
)


inm_no_load_plugins = BooleanTestParameter(
    argument="--no-load-plugins",
    environment_variable="INMANTA_NO_LOAD_PLUGINS",
    usage=(
        "Don't load plugins in the Project class.  "
        "When not using this option during the testing of plugins with the `project.get_plugin_function` method, "
        "it's possible that the module's `plugin/__init__.py` is loaded multiple times, "
        "which can cause issues when it has side effects, as they are executed multiple times as well."
    ),
)
