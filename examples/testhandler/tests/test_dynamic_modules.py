"""
Copyright 2021 Inmanta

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

import logging
import os
import subprocess
import sys

from inmanta import module


def test_unittest_reload(project, inmanta_plugins) -> None:
    """
    Verify that the unittest module's Python files get reloaded correctly for each compile.
    """
    project.add_mock_file("plugins", "submod.py", "X = 0")
    project.compile("import unittest")
    assert inmanta_plugins.unittest.submod.X == 0
    project.add_mock_file("plugins", "submod.py", "X = 42")
    project.compile("import unittest")
    assert inmanta_plugins.unittest.submod.X == 42


def test_create_module_reload(project, inmanta_plugins) -> None:
    """
    Verify that changes to dynamic modules (created with project.create_module) get reloaded correctly for each compile.
    """
    project.create_module("mycustommodule", "", "X = 0")
    project.compile("import mycustommodule")
    assert inmanta_plugins.mycustommodule.X == 0
    with open(
        os.path.join(
            project._test_project_dir,
            "libs",
            "mycustommodule",
            "inmanta_plugins",
            "mycustommodule",
            "__init__.py",
        ),
        "w",
    ) as fd:
        fd.write("X = 42")
    project.compile("import mycustommodule")
    assert inmanta_plugins.mycustommodule.X == 42


def test_dynamic_module_is_editable_v2(project, caplog) -> None:
    """
    Verify that a dynamic module is loaded as an editable V2 module whose source is its tree in libs/, without a warning
    that it is also a V1 module.
    """
    project.create_module("editablecheck", "x = 1", "X = 0")
    project.add_mock_file("plugins", "extra.py", "Y = 1")
    project.add_mock_file("templates", "t.j2", "hello")
    with caplog.at_level(logging.WARNING):
        project.compile("import editablecheck\nimport unittest")
    assert "installed as a V1 module and a V2 module" not in caplog.text

    module_dir = os.path.join(project._test_project_dir, "libs", "editablecheck")
    loaded = module.Project.get().modules
    mod = loaded["editablecheck"]
    assert isinstance(mod, module.ModuleV2)
    assert mod.is_editable()
    assert os.path.realpath(mod.path) == os.path.realpath(module_dir)
    assert str(mod.version) == "0.1.0"

    unittest_mod = loaded["unittest"]
    assert isinstance(unittest_mod, module.ModuleV2)
    unittest_dir = os.path.join(project._test_project_dir, "libs", "unittest")
    assert os.path.exists(
        os.path.join(unittest_dir, "inmanta_plugins", "unittest", "extra.py")
    )
    assert os.path.exists(os.path.join(unittest_dir, "templates", "t.j2"))


def test_dynamic_module_compiles_in_child_process(project) -> None:
    """
    Verify that a compile in another process, such as a compile on a server started by the test, loads the dynamic modules
    as V2 modules.
    """
    project.create_module("childcompile", "x = 1", "X = 0")
    project.compile("import childcompile\nimport unittest")
    result = subprocess.run(
        [sys.executable, "-m", "inmanta.app", "compile"],
        cwd=project._test_project_dir,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
