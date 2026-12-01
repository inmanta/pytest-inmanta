"""
Copyright 2026 Inmanta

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

Dynamic test modules: V2 module trees written by the tests themselves, made visible to the compiler as editable modules
without installing them.

The source root of each module is on ``sys.path``, and on ``PYTHONPATH`` for the processes the tests start, such as a
compile on a server. This makes ``<source dir>/inmanta_plugins/<name>`` a portion of the ``inmanta_plugins`` namespace
package, the same way an editable install does. That is all core needs to load an editable V2 module: it takes the source
root two levels up from the package's ``__init__.py``, next to ``setup.cfg``, and reads the version from ``setup.cfg``.
Nothing is written into the venv, so there is nothing to clean up and test runs that share a venv don't see each other's
modules.

A module is dropped when the test project changes or its source directory is removed.

The trees live in the project's ``libs/`` directory, which is also where core looks for V1 modules. Core warns on every
compile that such a module is installed both as a V1 and a V2 module. That warning is dropped for dynamic modules.
"""

import importlib
import importlib.metadata
import logging
import os
import pathlib
import shutil
import sys
import typing
from collections import abc

from inmanta import const, module

DYNAMIC_MODULE_VERSION = "0.1.0"

# Logged by core's inmanta.module when a module is found both in libs/ and as an installed V2 module
V1_AND_V2_WARNING = (
    "Module %s is installed as a V1 module and a V2 module: V1 will be ignored."
)

SETUP_CFG = """\
[metadata]
name = {package_name}
version = {version}
license = Test License

[options]
zip_safe = False
include_package_data = True
packages = find_namespace:
"""

PYPROJECT_TOML = """\
[build-system]
requires = ["setuptools", "wheel"]
build-backend = "setuptools.build_meta"
"""


def write_module(module_dir: str, name: str, initcf: str, initpy: str) -> None:
    """
    Write a V2 module tree with an empty files/ and templates/ directory.

    :param module_dir: The root directory of the tree. It must not exist yet, its parent must.
    :param name: The name of the module.
    :param initcf: The content of the module's model/_init.cf.
    :param initpy: The content of the module's plugin package, inmanta_plugins/<name>/__init__.py.
    :raises FileExistsError: `module_dir` already exists.
    """
    root = pathlib.Path(module_dir)
    root.mkdir()
    for subdir in ("model", "files", "templates"):
        (root / subdir).mkdir()
    plugin_dir = root / "inmanta_plugins" / name
    plugin_dir.mkdir(parents=True)
    (root / "model" / "_init.cf").write_text(initcf)
    (plugin_dir / "__init__.py").write_text(initpy)
    (root / "setup.cfg").write_text(
        SETUP_CFG.format(
            package_name=module.ModuleV2Source.get_package_name_for(name),
            version=DYNAMIC_MODULE_VERSION,
        )
    )
    (root / "pyproject.toml").write_text(PYPROJECT_TOML)


def v1_to_v2_subdir(name: str, v1_subdir: str) -> str:
    """
    Map a V1 module subdirectory to its place in a V2 module tree.

    :param name: The name of the module.
    :param v1_subdir: A subdirectory of a V1 module tree, relative to its root, with "/" as separator. For example
        "plugins", "plugins/sub" or "templates".
    :return: The same subdirectory in a V2 module tree, relative to its root. "plugins" maps to "inmanta_plugins/<name>";
        any other subdirectory is unchanged.
    """
    if v1_subdir == "plugins":
        return os.path.join("inmanta_plugins", name)
    if v1_subdir.startswith("plugins/"):
        return os.path.join("inmanta_plugins", name, v1_subdir[len("plugins") + 1 :])
    return v1_subdir


class DynamicModuleRegistry:
    """
    The dynamic modules of the current test project. Keeps the source root of each module on sys.path and PYTHONPATH. One
    instance serves the whole process.
    """

    def __init__(self) -> None:
        self._project_dir: typing.Optional[str] = None
        # module name -> source dir
        self._sources: dict[str, str] = {}
        # The sys.path and PYTHONPATH entries of the registered modules
        self._path_entries: list[str] = []

    def install(self, name: str, source_dir: str) -> None:
        """
        Make the V2 module tree at `source_dir` the source of module `name`. Registering a module again from the same
        source directory changes nothing.

        :param name: The name of the module.
        :param source_dir: The root directory of the module's tree, as written by `write_module`.
        :raises Exception: A module with this name is installed in the venv.
        """
        source_dir = os.path.realpath(source_dir)
        if self._sources.get(name) != source_dir:
            try:
                importlib.metadata.distribution(
                    module.ModuleV2Source.get_package_name_for(name)
                )
            except importlib.metadata.PackageNotFoundError:
                pass
            else:
                raise Exception(
                    f"Module {name} is already installed. A dynamic test module can't share its name with an installed module."
                )
            self._sources[name] = source_dir
        self._update_paths()

    def use_project(self, project_dir: str) -> None:
        """
        Make `project_dir` the current test project: drop every dynamic module whose source is outside of it.

        :param project_dir: The root directory of the test project.
        """
        project_dir = os.path.realpath(project_dir)
        if project_dir == self._project_dir:
            return
        self._project_dir = project_dir
        for name, source_dir in list(self._sources.items()):
            if not source_dir.startswith(project_dir + os.sep):
                del self._sources[name]
        self._update_paths()

    def is_dynamic(self, name: str) -> bool:
        """
        Whether a dynamic module is registered under this name.

        :param name: The name of a module.
        """
        return name in self._sources

    def prune(self) -> None:
        """
        Prepare the dynamic modules for a compile. Drop every dynamic module whose source directory no longer exists, and
        put the source roots of the other ones back on sys.path and PYTHONPATH if something removed them. Project.compile
        calls this before every compile.

        Remove the bytecode of the other ones. Python checks cached bytecode only against the size of the source file and
        its modification time, rounded down to the second. A test that rewrites a plugin file in the same second as the
        previous compile, without changing its size, would otherwise run the old code.
        """
        for name, source_dir in list(self._sources.items()):
            if not os.path.isdir(source_dir):
                del self._sources[name]
                continue
            for dirpath, dirnames, _ in os.walk(
                os.path.join(source_dir, const.PLUGINS_PACKAGE, name)
            ):
                if "__pycache__" in dirnames:
                    dirnames.remove("__pycache__")
                    shutil.rmtree(
                        os.path.join(dirpath, "__pycache__"), ignore_errors=True
                    )
        self._update_paths()

    def _update_paths(self) -> None:
        """
        Put the source root of every registered module at the end of sys.path and PYTHONPATH, and remove the entries of
        modules that were dropped. Something that restores sys.path or PYTHONPATH from a snapshot can drop the entries.
        prune puts them back, but a compile that doesn't go through Project.compile, such as a compile on a server, sees
        them as they are at that moment.

        In the test process the entries go last, so a file at the root of a module's tree can't shadow another module. In
        a child process, Python puts the PYTHONPATH entries before the standard library; write_module puts no Python files
        at the root of a tree. The plugin package is found in any position: ``inmanta_plugins`` is a namespace package,
        made of the ``inmanta_plugins`` directories of every entry.
        """
        entries: list[str] = sorted(self._sources.values())

        def update(current: abc.Sequence[str]) -> list[str]:
            return [
                *(
                    entry
                    for entry in current
                    if entry not in self._path_entries and entry not in entries
                ),
                *entries,
            ]

        # Change the list in place: other code may hold a reference to sys.path
        sys.path[:] = update(sys.path)
        current_pythonpath: str = os.environ.get("PYTHONPATH", "")
        pythonpath: list[str] = update(
            current_pythonpath.split(os.pathsep) if current_pythonpath else []
        )
        if pythonpath:
            os.environ["PYTHONPATH"] = os.pathsep.join(pythonpath)
        else:
            os.environ.pop("PYTHONPATH", None)
        self._path_entries = entries
        # Python caches directory listings: make sure new modules and plugin files are found
        importlib.invalidate_caches()


class V1AndV2WarningFilter(logging.Filter):
    """
    Drops core's warning that a module is installed both as a V1 and a V2 module, when that module is a dynamic module.
    """

    def __init__(self, registry: DynamicModuleRegistry) -> None:
        super().__init__()
        self._registry = registry

    def filter(self, record: logging.LogRecord) -> bool:
        if (
            record.msg != V1_AND_V2_WARNING
            or not isinstance(record.args, tuple)
            or len(record.args) != 1
        ):
            return True
        return not self._registry.is_dynamic(str(record.args[0]))


REGISTRY = DynamicModuleRegistry()
logging.getLogger(module.__name__).addFilter(V1AndV2WarningFilter(REGISTRY))
