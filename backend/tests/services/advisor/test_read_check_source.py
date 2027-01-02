"""Tests for the Advisor tool that reads the code of a check, called through the agent as the model would call it."""

from collections.abc import Iterator
from typing import Any

import pandas as pd
import pytest
from pydantic_ai import models
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from backend.app.mappers.fixed_entity_load_issue_collector import FixedEntityLoadIssueCollector
from backend.app.mappers.project_mapper import ProjectMapper
from backend.app.mappers.validation_mapper import ValidationMapper
from backend.app.models.validation import ValidationError
from backend.app.services.advisor.agent import build_agent
from backend.app.services.advisor.outbound import prepare_for_model
from backend.app.services.advisor.tools import AdvisorDeps, AdvisorSource, read_check_source
from backend.app.services.advisor.tools.read_check_source import CHECK_FILES, MAX_CODE_LENGTH, ROOT_DIR, find_check, read_functions
from backend.app.services.validation_service import ValidationService
from src.normalizer import ShapeShifter
from src.target_model.conformance import TargetModelConformanceValidator
from src.target_model.models import TargetModel
from src.validators.data_validators import ForeignKeyIntegrityValidator, NonEmptyResultValidator

TOOL = "read_check_source"
INTEGRITY_CHECK = "ForeignKeyIntegrityValidator.validate"

ORDERS: dict[str, Any] = {
    "type": "fixed",
    "public_id": "order_id",
    "keys": ["order_code"],
    "columns": ["order_code", "customer_code"],
    "values": [["O1", "C1"], ["O2", "missing"]],
    "foreign_keys": [
        {"entity": "customers", "local_keys": ["customer_code"], "remote_keys": ["code"], "constraints": {"allow_row_decrease": True}}
    ],
}
CUSTOMERS: dict[str, Any] = {"type": "fixed", "public_id": "customer_id", "keys": ["code"], "columns": ["code"], "values": [["C1"]]}


@pytest.fixture(autouse=True)
def no_model_requests() -> Iterator[None]:
    """Fail when a test would contact a real model."""
    with models.override_allow_model_requests(False):
        yield


async def read(**arguments: Any) -> tuple[str, AdvisorDeps, list[str]]:
    """Let a scripted model call the tool once, and return the text that it got back."""
    received: list[str] = []
    progress: list[str] = []

    def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        returned = [part for part in messages[-1].parts if isinstance(part, ToolReturnPart)]
        assert all(part.outcome == "success" for part in returned)
        received.extend(str(part.content) for part in returned)
        return ModelResponse(parts=[TextPart("done") if received else ToolCallPart(TOOL, arguments)])

    deps = AdvisorDeps(project_name="demo", report=progress.append)
    await build_agent(FunctionModel(respond)).run("question", deps=deps)
    return received[0], deps, progress


def find_name(message: str) -> str | None:
    """Return the name of the function that is found for a message."""
    function = find_check(read_functions(), message)
    return function.name if function else None


def structural_issue(text: str, **orders: Any) -> ValidationError:
    """Check a small project in which `orders` has other settings, and return the issue with this text."""
    entities = {"orders": {**ORDERS, **orders}, "customers": CUSTOMERS}
    project = {"metadata": {"name": "demo", "type": "shapeshifter-project"}, "entities": entities}
    result = ValidationService().validate_project(project)
    return next(issue for issue in result.errors + result.warnings if text in issue.message)


@pytest.mark.parametrize(
    "text, settings, name",
    [
        pytest.param("Field 'keys' is required", {"keys": None}, "FieldExistsValidator.rule_fail", id="without a code"),
        pytest.param(
            "which holds no values",
            {"foreign_keys": [{"entity": "customers", "local_keys": ["customer_code"], "remote_keys": ["customer_id"]}]},
            "ForeignKeyRemotePublicIdSpecification._check_foreign_key",
            id="with a code",
        ),
        pytest.param(
            "never available in this entity",
            {"extra_columns": {"label": "{does_not_exist}!"}},
            "ExtraColumnsExpressionSpecification._validate_interpolated_expression",
            id="with the place of the problem added",
        ),
        pytest.param("data provider code is required", {}, "ProjectProviderBindingService._append_text_error", id="in the backend"),
    ],
)
def test_structural_message_finds_its_check(text: str, settings: dict[str, Any], name: str) -> None:
    """Many structural messages have no useful code, so the text has to be enough."""
    issue = structural_issue(text, **settings)

    assert find_name(issue.message) == name


def test_target_model_message_finds_its_check() -> None:
    """The message is made by the same validator that the target model check uses."""
    target = TargetModel.model_validate(
        {
            "model": {"name": "Small Model", "version": "1.0.0"},
            "entities": {"orders": {"role": "fact", "public_id": "order_id", "columns": {"note": {"required": True, "type": "string"}}}},
        }
    )
    project = ProjectMapper.to_core(ProjectMapper.to_api_config({"entities": {"orders": ORDERS, "customers": CUSTOMERS}}, name="demo"))

    issues = TargetModelConformanceValidator().validate(target, project)

    messages = [issue.message for issue in issues if issue.code == "MISSING_REQUIRED_COLUMN"]
    assert [find_name(message) for message in messages] == ["RequiredColumnsConformanceValidator.validate_entity"]


def test_data_message_finds_its_check() -> None:
    """The values in a message can have the same quotation marks and brackets as the message itself."""
    link = ORDERS["foreign_keys"][0]
    local = pd.DataFrame({"customer_code": ["('C9', 2)", "not found in 'customers'", "{code}"]})
    [orphans] = ForeignKeyIntegrityValidator.validate(local, pd.DataFrame({"code": ["C1"]}), link, "orders")
    [empty] = NonEmptyResultValidator.validate(pd.DataFrame(), "orders")

    assert find_name(orphans.message) == INTEGRITY_CHECK
    assert find_name(empty.message) == "NonEmptyResultValidator.validate"


@pytest.mark.asyncio
async def test_linking_message_finds_its_check() -> None:
    """Core writes the code of this message in lower case, and the backend changes it to upper case."""
    project = ProjectMapper.to_core(ProjectMapper.to_api_config({"entities": {"orders": ORDERS, "customers": CUSTOMERS}}, name="demo"))
    normalizer = ShapeShifter(project)
    await normalizer.normalize()
    issues = [ValidationMapper.from_linker_issue(issue) for validator in normalizer.linker.validators for issue in validator.issues]
    [issue] = [issue for issue in issues if issue.code == "ROW_COUNT_MISMATCH"]

    assert find_name(issue.message) == "ForeignKeyConstraintValidator.validate_after_merge"
    assert find_name(issue.code) == "ForeignKeyConstraintValidator.validate_after_merge"


@pytest.mark.asyncio
async def test_message_that_two_checks_can_write() -> None:
    """Only one of these checks is for fixed entities, so the model must know about the other one."""
    message = "Entity 'sample': Field 'public_id' is required but missing. "

    text, _, _ = await read(message=message)

    assert text.startswith("function: FixedEntityFieldsSpecification.is_satisfied_by\n")
    assert "same_message: FieldExistsValidator.rule_fail\n" in text
    assert "same_message" not in (await read(message=message.replace("public_id", "keys")))[0]


@pytest.mark.parametrize(
    "message",
    [
        "FK_DATA_INTEGRITY",
        "fk_data_integrity",
        "The warning FK_DATA_INTEGRITY for 'site'",
        " 3 foreign  key\nvalue(s) not found in 'site' (1, 2, 3) ",
    ],
)
def test_code_and_blanks_of_a_message(message: str) -> None:
    """The model can send the code instead of the text, also with other words, or the text with other line breaks."""
    assert find_name(message) == INTEGRITY_CHECK


@pytest.mark.asyncio
async def test_check_is_described_with_its_code() -> None:
    """The model gets the place, the purpose of the class, the code as it is written, and where to read on."""
    text, deps, progress = await read(message="1 foreign key value(s) not found in 'customers' (missing)")

    heading, code = text.split("\ncode:\n")
    lines = heading.splitlines()
    assert lines[0] == f"function: {INTEGRITY_CHECK}"
    assert lines[1].startswith("file: src/validators/data_validators.py, lines ")
    assert lines[2] == "class: Validate referential integrity of foreign keys."
    assert lines[3] == "calls: compare_foreign_key_values"
    first, last = (int(number) for number in lines[1].rsplit("lines ")[1].split(" to "))
    source = (ROOT_DIR / "src/validators/data_validators.py").read_text(encoding="utf-8").splitlines()
    assert code.splitlines() == source[first - 1 : last]
    assert code.splitlines()[0] == "    @staticmethod"
    assert deps.sources == [AdvisorSource(kind="document", label=f"Read the check `{INTEGRITY_CHECK}`")]
    assert progress == ["Reading the code of a check"]


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["compare_foreign_key_values", "ProjectSpecification.get_entity_columns", "get_entity_columns()"])
async def test_function_that_a_check_uses(name: str) -> None:
    """A function can be read with its full name, or with a name that only one class uses."""
    text, deps, _ = await read(function_name=name)

    assert f"def {name.removesuffix('()').rpartition('.')[2]}(" in text
    [source] = deps.sources
    assert source.label.startswith("Read the function `")


@pytest.mark.asyncio
async def test_condition_in_another_function_of_the_class() -> None:
    """The function with the message of a field check does not call the one with its condition."""
    text, _, _ = await read(message="Entity 'site': Field 'keys' is required but missing. ")

    assert "same_class: FieldExistsValidator.rule_predicate" in text
    assert "dotexists" in (await read(function_name="FieldExistsValidator.rule_predicate"))[0]


@pytest.mark.asyncio
async def test_calls_of_inherited_functions_are_named_by_their_class() -> None:
    """The name can be used in the next call, so it must be the one of the class that has the function."""
    functions = read_functions()
    names = {function.name for function in functions}
    calls = {call for function in functions for call in read_check_source.find_calls(functions, function)}

    assert calls <= names
    assert {"ProjectSpecification.get_entity_columns", "Specification.add_warning", INTEGRITY_CHECK} <= calls


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "arguments",
    [
        pytest.param({"message": "The moon is made of cheese"}, id="message"),
        pytest.param({"message": "missing"}, id="short message"),
        pytest.param({"function_name": "no_such_function"}, id="function"),
        pytest.param({"function_name": "backend/app/core/config.py"}, id="path"),
        pytest.param({"function_name": "../../../../etc/passwd"}, id="path outside the application"),
        pytest.param({"message": "src/validators/data_validators.py"}, id="path as message"),
    ],
)
async def test_check_that_is_not_found(arguments: dict[str, Any]) -> None:
    """The model is told not to guess, and nothing is listed as a source."""
    text, deps, _ = await read(**arguments)

    assert text == read_check_source.NOT_FOUND
    assert deps.sources == []


@pytest.mark.asyncio
async def test_message_from_a_file_outside_the_list_is_not_found() -> None:
    """The message names a setting that a listed check uses too, but that check does not write the message."""
    project = {"options": {"fixed_entity_types": ["int"]}, "entities": {"orders": ORDERS}}
    [error] = FixedEntityLoadIssueCollector().collect(project, "demo").errors
    assert "options.fixed_entity_types" in error.message

    text, deps, _ = await read(message=error.message)

    assert text == read_check_source.NOT_FOUND
    assert deps.sources == []


@pytest.mark.asyncio
async def test_name_that_several_classes_use() -> None:
    """The model gets the full names, so that it can choose one."""
    text, _, _ = await read(function_name="rule_predicate")

    assert text.startswith(read_check_source.NOT_FOUND)
    assert "FieldExistsValidator.rule_predicate, " in text


@pytest.mark.asyncio
async def test_call_without_arguments() -> None:
    """A wrong call gets a normal result, because a second one would end the question."""
    assert (await read())[0] == "Give the text of a message or the name of a function."


@pytest.mark.asyncio
async def test_message_is_used_when_the_function_is_unknown() -> None:
    """The model can fill in both arguments, and guess the name."""
    text, deps, _ = await read(message="FK_DATA_INTEGRITY", function_name="check_links")

    assert text.startswith(f"function: {INTEGRITY_CHECK}\n")
    assert deps.sources[0].label.startswith("Read the check")


def test_all_listed_files_exist() -> None:
    """A file that is moved or renamed must be changed in the list, or its checks are no longer found."""
    for pattern in CHECK_FILES:
        assert list(ROOT_DIR.glob(pattern)), pattern
    assert {function.file.rpartition("/")[0] for function in read_functions()} == {
        "src/specifications",
        "src/validators",
        "src/target_model",
        "backend/app/validators",
        "backend/app/services",
        "backend/app/utils",
    }


def test_no_function_is_cut_or_changed() -> None:
    """The model must get the code as it runs. Raise the limit, or split the function, when this fails."""
    functions = read_functions()
    for function in functions:
        text = read_check_source.describe_function(functions, function)
        code = text.split("\ncode:\n", 1)[1]
        assert len(code) <= MAX_CODE_LENGTH, function.name
        assert prepare_for_model(text) == text, function.name


@pytest.mark.asyncio
async def test_long_function_is_cut(monkeypatch: pytest.MonkeyPatch) -> None:
    """The model is told that the end is missing."""
    monkeypatch.setattr(read_check_source, "MAX_CODE_LENGTH", 100)

    text, _, _ = await read(message="FK_DATA_INTEGRITY")

    code = text.split("\ncode:\n")[1]
    assert code.splitlines()[-1].startswith("[Cut: only the first 100 of ")
    assert len(code) < 200
