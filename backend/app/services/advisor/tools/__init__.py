"""Read-only tools that the Advisor's model can call, with one tool in each file.

The application chooses the project, so no tool has a project argument. Every result goes through
`prepare_for_model`.

To add a tool, put a function with `@Tools.register()` in a new file in this folder. All files are imported
below, and the agent offers every registered tool. Import a tool from its own file: `tools.read_entity` is
the file, not the function.

The model receives each tool's function name, docstring, and parameter types, and uses them to decide when and
how to call the tool. Write the docstring for the model, and describe each parameter under `Args:`. Changing a
docstring changes how the Advisor behaves.
"""

from pathlib import Path

from backend.app.services.advisor.tools.base import AdvisorDeps, AdvisorSource, Tools, ToolsRegistry

__all__ = ["AdvisorDeps", "AdvisorSource", "Tools", "ToolsRegistry"]

Tools.scan(__name__, str(Path(__file__).parent))
