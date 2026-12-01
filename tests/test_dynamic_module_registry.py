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
"""

import importlib
import importlib.metadata
import importlib.util
import logging
import os
import pathlib
import shutil
import subprocess
import sys
import typing

import pytest

from inmanta import module
from pytest_inmanta import dynamic_modules


@pytest.fixture
def registry(
    monkeypatch: pytest.MonkeyPatch,
) -> typing.Iterator[dynamic_modules.DynamicModuleRegistry]:
    """
    A fresh registry whose changes to sys.path, PYTHONPATH and sys.modules are undone after the test.
    """
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.delenv("PYTHONPATH", raising=False)
    modules_before = set(sys.modules)
    yield dynamic_modules.DynamicModuleRegistry()
    for name in set(sys.modules) - modules_before:
        if name.startswith("inmanta_plugins."):
            del sys.modules[name]


def create_module(
    registry: dynamic_modules.DynamicModuleRegistry,
    project_dir: pathlib.Path,
    name: str,
) -> pathlib.Path:
    module_dir = project_dir / "libs" / name
    module_dir.parent.mkdir(parents=True, exist_ok=True)
    dynamic_modules.write_module(str(module_dir), name, "", "X = 1")
    registry.install(name, str(module_dir))
    return module_dir


def is_importable(name: str) -> bool:
    sys.modules.pop(f"inmanta_plugins.{name}", None)
    try:
        importlib.import_module(f"inmanta_plugins.{name}")
    except ImportError:
        return False
    return True


def test_module_is_importable_from_its_tree(registry, tmp_path) -> None:
    """
    A dynamic module's plugin package and its submodules are imported from its tree in libs/, without installing it.
    """
    registry.use_project(str(tmp_path / "project"))
    module_dir = create_module(registry, tmp_path / "project", "dynimport")
    (module_dir / "inmanta_plugins" / "dynimport" / "sub.py").write_text("Y = 2")

    assert is_importable("dynimport")
    plugin_package = sys.modules["inmanta_plugins.dynimport"]
    # Imported through the symlink in the links directory
    assert plugin_package.__file__ is not None
    assert os.path.realpath(plugin_package.__file__) == os.path.realpath(
        module_dir / "inmanta_plugins" / "dynimport" / "__init__.py"
    )
    assert importlib.import_module("inmanta_plugins.dynimport.sub").Y == 2
    with pytest.raises(importlib.metadata.PackageNotFoundError):
        importlib.metadata.distribution("inmanta-module-dynimport")


def test_project_change_drops_other_projects_modules(registry, tmp_path) -> None:
    """
    Switching to another test project drops the dynamic modules of the previous one.
    """
    project1 = tmp_path / "project1"
    registry.use_project(str(project1))
    create_module(registry, project1, "dynproject")
    assert is_importable("dynproject")

    project2 = tmp_path / "project2"
    registry.use_project(str(project2))
    # The previous project's tree is still on disk, but its module is no longer visible
    assert (project1 / "libs" / "dynproject").is_dir()
    assert not is_importable("dynproject")

    create_module(registry, project2, "dynproject")
    assert is_importable("dynproject")


def test_removed_module_is_not_importable(registry, tmp_path) -> None:
    """
    A dynamic module whose tree was removed can't be imported, and prune drops it.
    """
    registry.use_project(str(tmp_path / "project"))
    module_dir = create_module(registry, tmp_path / "project", "dynprune")
    shutil.rmtree(module_dir)
    assert not is_importable("dynprune")

    registry.prune()
    create_module(registry, tmp_path / "project", "dynprune")
    assert is_importable("dynprune")


def links_entry(project_dir: pathlib.Path) -> str:
    return os.path.join(os.path.realpath(project_dir), dynamic_modules.LINKS_DIR)


def test_path_entry_returns_after_reset(registry, tmp_path) -> None:
    """
    prune puts the links directory back on sys.path if something removed it.
    """
    registry.use_project(str(tmp_path / "project"))
    create_module(registry, tmp_path / "project", "dynsyspath")
    sys.path.remove(links_entry(tmp_path / "project"))
    assert not is_importable("dynsyspath")

    registry.prune()
    assert sys.path[-1] == links_entry(tmp_path / "project")
    assert is_importable("dynsyspath")


def test_only_plugin_packages_are_importable(registry, tmp_path) -> None:
    """
    Of a dynamic module's tree, only its plugin package is importable: not the other directories or files at its root.
    """
    registry.use_project(str(tmp_path / "project"))
    module_dir = create_module(registry, tmp_path / "project", "dynonly")
    (module_dir / "dynonlystray.py").write_text("")
    (module_dir / "dynonlydir").mkdir()
    importlib.invalidate_caches()

    assert is_importable("dynonly")
    assert importlib.util.find_spec("dynonlystray") is None
    assert importlib.util.find_spec("dynonlydir") is None
    # Other directories with these names may exist on sys.path, but none in the module's tree
    for name in ("model", "templates", "files"):
        spec = importlib.util.find_spec(name)
        locations = [] if spec is None else list(spec.submodule_search_locations or [])
        assert not any(
            location.startswith(os.path.realpath(module_dir)) for location in locations
        ), name


def test_install_needs_a_project(registry, tmp_path) -> None:
    """
    A dynamic module can only be registered for a test project.
    """
    module_dir = tmp_path / "libs" / "dynnoproject"
    module_dir.parent.mkdir(parents=True)
    dynamic_modules.write_module(str(module_dir), "dynnoproject", "", "")
    with pytest.raises(Exception, match="no test project"):
        registry.install("dynnoproject", str(module_dir))


def test_installed_module_name_is_refused(registry, tmp_path) -> None:
    """
    A dynamic module can't take the name of an installed module.
    """
    # std is a dependency of pytest-inmanta
    importlib.metadata.distribution("inmanta-module-std")
    registry.use_project(str(tmp_path / "project"))
    with pytest.raises(
        Exception, match="can't share its name with an installed module"
    ):
        create_module(registry, tmp_path / "project", "std")


def test_module_name_with_underscore(tmp_path) -> None:
    """
    A dynamic module whose name contains an underscore has valid V2 metadata.
    """
    module_dir = tmp_path / "libs" / "dyn_underscore"
    module_dir.parent.mkdir(parents=True)
    dynamic_modules.write_module(str(module_dir), "dyn_underscore", "", "")
    loaded = module.Module.from_path(str(module_dir))
    assert isinstance(loaded, module.ModuleV2)
    assert loaded.name == "dyn_underscore"


def test_rewritten_plugin_file_is_reloaded(registry, tmp_path) -> None:
    """
    A plugin file rewritten with the same size and modification time is loaded again from source after prune.
    """
    registry.use_project(str(tmp_path / "project"))
    module_dir = create_module(registry, tmp_path / "project", "dynrewrite")
    assert importlib.import_module("inmanta_plugins.dynrewrite").X == 1

    init = module_dir / "inmanta_plugins" / "dynrewrite" / "__init__.py"
    stat = init.stat()
    init.write_text("X = 2")
    os.utime(init, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    del sys.modules["inmanta_plugins.dynrewrite"]

    registry.prune()
    assert importlib.import_module("inmanta_plugins.dynrewrite").X == 2


def test_v1_and_v2_warning_filter(registry, tmp_path) -> None:
    """
    Core's warning that a module is installed as a V1 and a V2 module is dropped for dynamic modules only.
    """
    registry.use_project(str(tmp_path / "project"))
    create_module(registry, tmp_path / "project", "dynwarning")
    log_filter = dynamic_modules.V1AndV2WarningFilter(registry)

    def get_record(name: str) -> logging.LogRecord:
        return logging.LogRecord(
            "inmanta.module",
            logging.WARNING,
            __file__,
            0,
            dynamic_modules.V1_AND_V2_WARNING,
            (name,),
            None,
        )

    assert not log_filter.filter(get_record("dynwarning"))
    assert log_filter.filter(get_record("othermodule"))


def is_importable_in_subprocess(name: str) -> bool:
    result = subprocess.run(
        [sys.executable, "-c", f"import inmanta_plugins.{name}"],
        capture_output=True,
    )
    return result.returncode == 0


def test_module_is_importable_in_subprocess(registry, tmp_path, monkeypatch) -> None:
    """
    A child process, such as a compile on a server started by the test, imports a dynamic module through PYTHONPATH. The
    PYTHONPATH entries that were already set are kept.
    """
    monkeypatch.setenv("PYTHONPATH", str(tmp_path / "other"))
    project1 = tmp_path / "project1"
    registry.use_project(str(project1))
    create_module(registry, project1, "dynsubprocess")
    assert is_importable_in_subprocess("dynsubprocess")
    assert os.environ["PYTHONPATH"].split(os.pathsep) == [
        str(tmp_path / "other"),
        links_entry(project1),
    ]

    project2 = tmp_path / "project2"
    registry.use_project(str(project2))
    assert not is_importable_in_subprocess("dynsubprocess")
    assert os.environ["PYTHONPATH"].split(os.pathsep) == [
        str(tmp_path / "other"),
        links_entry(project2),
    ]
