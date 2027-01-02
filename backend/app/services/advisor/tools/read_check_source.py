"""The Advisor tool that reads the code of the check behind a message."""

import ast
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from functools import cached_property
from itertools import chain
from pathlib import Path

from pydantic_ai import RunContext

from backend.app.services.advisor.outbound import prepare_for_model
from backend.app.services.advisor.tools.base import AdvisorDeps, AdvisorSource, Tools

ROOT_DIR = Path(__file__).resolve().parents[5]

# The only code that the Advisor reads. The model cannot name a file. Core comes first: where the backend mentions the code
# of a message, it usually only handles a message that Core has made.
CHECK_FILES = (
    "src/specifications/*.py",
    "src/validators/*.py",
    "src/target_model/*.py",
    "backend/app/validators/*.py",
    "backend/app/services/validation_service.py",
    "backend/app/services/project_provider_binding_service.py",
    "backend/app/services/project_data_provider_service.py",
    "backend/app/utils/fixed_entity_errors.py",
)

MIN_FIXED_CHARACTERS = 12
"""How many characters of a text in the code must be fixed. A shorter text would match messages of other checks."""

MAX_CODE_LENGTH = 8_000
"""How many characters of a function the model gets."""

NOT_FOUND = (
    "The check was not found. It can be in code that this tool does not read. Say that you could not read the check, and do not "
    "guess how it works."
)

_BLANKS = re.compile(r"\s+")
_ANYTHING = "\0"
"""Stands for a {...} in the text of an f-string."""


@dataclass(frozen=True)
class CheckFunction:
    """A function or method in one of the files with checks."""

    file: str
    source: str
    """The text of the whole file."""
    node: ast.FunctionDef | ast.AsyncFunctionDef
    owner: ast.ClassDef | None
    """The class of a method."""

    @property
    def name(self) -> str:
        """Return the name, which starts with the class for a method."""
        return f"{self.owner.name}.{self.node.name}" if self.owner else self.node.name

    @cached_property
    def texts(self) -> list[list[str]]:
        """Return the fixed parts of each text in the code, such as a message, without the description of the function."""
        return list(_find_texts(self.node.body[1:] if ast.get_docstring(self.node) else self.node.body))


@Tools.register()
async def read_check_source(ctx: RunContext[AdvisorDeps], message: str | None = None, function_name: str | None = None) -> str:
    """Read the code of the check that produced a message, to explain what it compares or whether the message can be wrong.

    Give either the message, or the name of a function from an earlier result. Works for messages of the structural, target
    model and data checks. The code is the one that this application runs. It shows how the check works, not what is in the
    project: read the entities or diagnose the link for that.
    calls lists functions that the check uses, and same_class the other functions of its class. The condition of a check can
    be in one of them. same_message lists other checks with the same text, so the message can come from one of them instead.
    Read any of them with function_name.

    Args:
        message: The text of the message as it was shown, or its code, such as FK_DATA_INTEGRITY. The text is better, because
            several checks can use one code.
        function_name: The name of a function, such as compare_foreign_key_values or ForeignKeyIntegrityValidator.validate.
    """
    if not message and not function_name:
        return prepare_for_model("Give the text of a message or the name of a function.")

    ctx.deps.report("Reading the code of a check")
    functions = read_functions()
    function = find_function(functions, function_name) if function_name else None
    kind = "function"
    if function is None and message:
        function, kind = find_check(functions, message), "check"
    if function is None:
        return prepare_for_model(f"{NOT_FOUND} {_suggest_functions(functions, function_name)}".strip())

    others = find_others(functions, function, message) if kind == "check" and message else []
    text = prepare_for_model(describe_function(functions, function, others))
    ctx.deps.add_source(AdvisorSource(kind="document", label=f"Read the {kind} `{function.name}`"))
    return text


def read_functions() -> list[CheckFunction]:
    """Return all functions and methods in the files with checks. Reads the code as text, and never runs it."""
    functions: list[CheckFunction] = []
    for path in chain.from_iterable(sorted(ROOT_DIR.glob(pattern)) for pattern in CHECK_FILES):
        source = path.read_text(encoding="utf-8")
        for node in ast.parse(source).body:
            owner = node if isinstance(node, ast.ClassDef) else None
            functions.extend(
                CheckFunction(file=path.relative_to(ROOT_DIR).as_posix(), source=source, node=child, owner=owner)
                for child in (owner.body if owner else [node])
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
            )
    return functions


def find_check(functions: list[CheckFunction], message: str) -> CheckFunction | None:
    """Return the function that contains the text of a message, or its code when no text matches.

    The text with the most fixed characters decides, because a short text can also be part of another message. The name of a
    setting does not count as a text, because messages of other checks, and of code that is not read, can contain it too.
    """
    message = _BLANKS.sub(" ", message).strip()
    best, most_characters = None, MIN_FIXED_CHARACTERS - 1
    for function in functions:
        for parts in function.texts:
            characters = sum(len(part) for part in parts)
            if characters > most_characters and not _is_setting_name(parts) and _contains_in_order(message, parts):
                best, most_characters = function, characters
    if best:
        return best
    # Core writes some codes in lower case, and the backend changes them to upper case.
    return next((function for function in functions if [message.lower()] in _lower_texts(function)), None)


def find_others(functions: list[CheckFunction], check: CheckFunction, message: str) -> list[CheckFunction]:
    """Return the other functions with a text that matches a message from its start to its end.

    Some checks have the same text, such as the one for a missing field in any entity and the one for fixed entities.
    """
    message = _BLANKS.sub(" ", message).strip()

    def matches(parts: list[str]) -> bool:
        is_long_enough = sum(len(part) for part in parts) >= MIN_FIXED_CHARACTERS
        return is_long_enough and message.startswith(parts[0]) and message.endswith(parts[-1]) and _contains_in_order(message, parts)

    return [function for function in functions if function is not check and any(matches(parts) for parts in function.texts)]


def find_function(functions: list[CheckFunction], name: str) -> CheckFunction | None:
    """Return the function with a full name, or with a name that only one class uses."""
    name = name.strip().removesuffix("()")
    if exact := next((function for function in functions if function.name == name), None):
        return exact
    methods = [function for function in functions if function.node.name == name]
    return methods[0] if len(methods) == 1 else None


def _suggest_functions(functions: list[CheckFunction], name: str | None) -> str:
    """Return the full names of the methods that share a name, or nothing."""
    methods = [function.name for function in functions if name and function.node.name == name.strip().removesuffix("()")]
    return f"Several classes have a function with this name: {', '.join(methods)}" if methods else ""


def _find_texts(nodes: list[ast.stmt]) -> Iterator[list[str]]:
    """Return the fixed parts of each text below the nodes. In an f-string, each {...} separates two parts."""
    pending: list[ast.AST] = list(nodes)
    while pending:
        node = pending.pop()
        if isinstance(node, ast.JoinedStr):
            parts = [part.value for part in node.values if isinstance(part, ast.Constant)]
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            parts = [node.value]
        else:
            pending.extend(ast.iter_child_nodes(node))
            continue
        # A message can lose the blanks at its ends, for example when it is copied.
        yield _BLANKS.sub(" ", _ANYTHING.join(str(part) for part in parts)).strip().split(_ANYTHING)


def _contains_in_order(message: str, parts: list[str]) -> bool:
    """Return whether a message contains all parts, one after another, with anything between them."""
    position = 0
    for part in parts:
        start = message.find(part, position)
        if start < 0:
            return False
        position = start + len(part)
    return True


def _is_setting_name(parts: list[str]) -> bool:
    """Return whether a text is one word, such as `extra_columns`, and not the code of a message, which is in upper case."""
    return len(parts) == 1 and " " not in parts[0] and not parts[0].isupper()


def _lower_texts(function: CheckFunction) -> list[list[str]]:
    """Return the texts of a function in lower case."""
    return [[part.lower() for part in parts] for parts in function.texts]


def describe_function(functions: list[CheckFunction], function: CheckFunction, others: Sequence[CheckFunction] = ()) -> str:
    """Return the place, the class and the code of a function, and the functions that the model can read next."""
    node = function.node
    first_line = min([node.lineno, *(decorator.lineno for decorator in node.decorator_list)])
    code = "\n".join(function.source.splitlines()[first_line - 1 : node.end_lineno])
    if len(code) > MAX_CODE_LENGTH:
        code = f"{code[:MAX_CODE_LENGTH]}\n[Cut: only the first {MAX_CODE_LENGTH:,} of {len(code):,} characters are shown.]"

    lines = [f"function: {function.name}", f"file: {function.file}, lines {first_line} to {node.end_lineno}"]
    if others:
        lines.append(f"same_message: {', '.join(other.name for other in others)}")
    if function.owner:
        if description := ast.get_docstring(function.owner):
            lines.append(f"class: {description}")
        siblings = [other.name for other in functions if other.owner is function.owner and other.node is not node]
        if siblings:
            lines.append(f"same_class: {', '.join(siblings)}")
    if calls := find_calls(functions, function):
        lines.append(f"calls: {', '.join(calls)}")
    # As text, not as YAML, which would put the code in one quoted line.
    return "\n".join([*lines, "code:", code])


def find_calls(functions: list[CheckFunction], function: CheckFunction) -> list[str]:
    """Return the names of the functions in the files with checks that a function calls, in the order of the code."""
    calls: dict[str, None] = {}
    for node in ast.walk(function.node):
        if isinstance(node, ast.Call) and (called := _resolve_call(functions, function, node.func)):
            calls.setdefault(called.name)
    calls.pop(function.name, None)
    return list(calls)


def _resolve_call(functions: list[CheckFunction], caller: CheckFunction, called: ast.expr) -> CheckFunction | None:
    """Return the function behind a call such as `compare(...)`, `self.compare(...)` or `Validator.compare(...)`.

    The type of any other object is not known, so a call such as `issue.compare(...)` gives None.
    """
    if isinstance(called, ast.Name):
        return next((function for function in functions if function.name == called.id), None)
    if not isinstance(called, ast.Attribute):
        return None
    receiver = called.value
    if isinstance(receiver, ast.Call) and isinstance(receiver.func, ast.Name) and receiver.func.id == "super":
        owners = _base_names(caller.owner)
    elif isinstance(receiver, ast.Name) and receiver.id in ("self", "cls") and caller.owner:
        owners = [caller.owner.name]
    elif isinstance(receiver, ast.Name):
        owners = [receiver.id]
    else:
        return None
    return _find_method(functions, owners, called.attr)


def _find_method(functions: list[CheckFunction], owners: list[str], name: str) -> CheckFunction | None:
    """Return a method of the first of these classes that has it. Searches the base classes after the classes themselves."""
    seen: set[str] = set()
    while owners:
        owner_name, *owners = owners
        if owner_name in seen:
            continue
        seen.add(owner_name)
        methods = [function for function in functions if function.owner and function.owner.name == owner_name]
        if found := next((method for method in methods if method.node.name == name), None):
            return found
        owners += _base_names(methods[0].owner if methods else None)
    return None


def _base_names(owner: ast.ClassDef | None) -> list[str]:
    """Return the names of the classes that a class is based on."""
    return [base.id for base in owner.bases if isinstance(base, ast.Name)] if owner else []
