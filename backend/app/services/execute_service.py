"""Service for executing full workflow."""

from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

from loguru import logger

from backend.app.authorization.models import Action, AuthorizedResource, ResourceType
from backend.app.core.state_manager import ApplicationStateManager
from backend.app.mappers.output_expectation_mapper import OutputExpectationMapper
from backend.app.mappers.project_mapper import ProjectMapper
from backend.app.mappers.project_name_mapper import ProjectNameMapper
from backend.app.models.execute import DispatcherMetadata, ExecuteRequest, ExecuteResult
from backend.app.models.project import Project
from backend.app.services.project_service import ProjectService
from backend.app.services.validation_service import ValidationService
from src.dispatch import Dispatchers
from src.model import ShapeShiftProject
from src.path_resolution import resolve_contained_path
from src.sidecars.expectations import ExpectationsSidecar, load_expectations_sidecar
from src.specifications import CompositeProjectSpecification
from src.specifications.output_expectations import OutputExpectationsSpecification
from src.workflow import workflow


class ExecuteService:
    """Service for executing full Shape Shifter workflow."""

    def __init__(
        self,
        state: ApplicationStateManager | None = None,
        project_service: ProjectService | None = None,
        validation_service: ValidationService | None = None,
    ):
        self.state: ApplicationStateManager = state or ApplicationStateManager()
        self.project_service: ProjectService = project_service or ProjectService()
        self.validation_service: ValidationService = validation_service or ValidationService()

    def get_dispatchers(self) -> list[DispatcherMetadata]:
        """Get list of available dispatchers with metadata."""
        dispatchers = []

        for key, dispatcher_cls in Dispatchers.items.items():
            # Get target_type and description from registry options
            registry_opts: Any | dict[Any, Any] = getattr(dispatcher_cls, "_registry_opts", {})

            dispatchers.append(
                DispatcherMetadata(
                    key=key,
                    target_type=registry_opts.get("target_type", "unknown"),
                    description=registry_opts.get("description", ""),
                    extension=registry_opts.get("extension", None),
                )
            )

        return dispatchers

    async def execute_workflow(self, authorized_project: AuthorizedResource, request: ExecuteRequest) -> ExecuteResult:
        """Execute full Shape Shifter workflow.

        Args:
            authorized_project: Server-authorized project resource
            request: Execution request parameters

        Returns:
            ExecuteResult with execution details

        Raises:
            PermissionError: If the resource is not authorized for project execution
            ValueError: If dispatcher key is invalid
            Exception: If workflow execution fails
        """
        if not isinstance(authorized_project, AuthorizedResource) or (
            authorized_project.action != Action.EXECUTE
            or authorized_project.resource.resource_type != ResourceType.PROJECT
            or authorized_project.resource.lifecycle_state != "active"
        ):
            raise PermissionError("Project is not authorized for execution")

        project_name = authorized_project.resource.locator
        if request.dispatcher_key not in Dispatchers.items:
            raise ValueError(f"Invalid dispatcher key: {request.dispatcher_key}. " f"Available: {', '.join(Dispatchers.items.keys())}")

        is_satisfied: bool | None = None
        target_type: str = "unknown"

        try:
            # Load API project
            project: Project = self.project_service.load_project(project_name)

            # Convert to core project using mapper (resolves file paths based on location field)
            core_project: ShapeShiftProject = ProjectMapper.to_core(project)
            expectations_sidecar: ExpectationsSidecar = load_expectations_sidecar(core_project.filename)

            dispatcher_meta: DispatcherMetadata = next(d for d in self.get_dispatchers() if d.key == request.dispatcher_key)
            target_type = dispatcher_meta.target_type

            if request.run_validation:
                is_satisfied, validation_errors = await self._validate_project(core_project, expectations_sidecar)
                if not is_satisfied:
                    error_details = "\n".join(validation_errors) if validation_errors else "Project configuration validation failed"
                    return ExecuteResult(
                        success=False,
                        message="Validation failed. Please fix errors before executing workflow.",
                        target=request.target if target_type == "database" else "",
                        dispatcher_key=request.dispatcher_key,
                        target_type=target_type,
                        entity_count=0,
                        validation_passed=False,
                        error_details=error_details,
                        download_path=None,
                    )
            else:
                expectation_specification = OutputExpectationsSpecification(core_project.cfg, expectations_sidecar)
                if not expectation_specification.is_satisfied_by():
                    error_details = "\n".join(str(error) for error in expectation_specification.errors)
                    for error in expectation_specification.errors:
                        logger.error("Output expectation configuration error: {}", error)
                    return ExecuteResult(
                        success=False,
                        message="Output expectation declarations are invalid.",
                        target=request.target if target_type == "database" else "",
                        dispatcher_key=request.dispatcher_key,
                        target_type=target_type,
                        entity_count=0,
                        validation_passed=None,
                        error_details=error_details,
                        download_path=None,
                    )

            target: str = self.resolve_output_target(project_name, request.target, target_type)
            target_with_timestamp: str = self._add_timestamp_to_file_target(target, target_type)

            output_identifier: str = self._output_identifier(project_name, target_with_timestamp, target_type)
            download_path: str | None = self._build_download_path(project_name, output_identifier, target_type)

            logger.info(
                f"Executing workflow for project '{project_name}' with dispatcher "
                f"'{request.dispatcher_key}' -> '{target_with_timestamp}'"
            )

            expectation_evaluation = await workflow(
                project=core_project,
                target=target_with_timestamp,
                translate=request.translate,
                target_type=request.dispatcher_key,
                drop_foreign_keys=request.drop_foreign_keys,
                default_entity=request.default_entity,
                env_file=None,  # Already resolved in project
                expectations_sidecar=expectations_sidecar,
            )

            output_expectation_results = OutputExpectationMapper.to_api_results(expectation_evaluation)
            entity_count: int = len(core_project.entities)

            if expectation_evaluation is not None and not expectation_evaluation.passed:
                failed_reasons = [result.failure_reason for result in output_expectation_results if result.failure_reason]
                logger.error("Output expectation checks failed: {} of {} checks", len(failed_reasons), len(output_expectation_results))
                return ExecuteResult(
                    success=False,
                    message="Output expectation checks failed; no output was written.",
                    target=request.target if target_type == "database" else "",
                    dispatcher_key=request.dispatcher_key,
                    target_type=target_type,
                    entity_count=0,
                    validation_passed=is_satisfied,
                    error_details="\n".join(failed_reasons) if failed_reasons else None,
                    download_path=None,
                    output_expectation_results=output_expectation_results,
                )

            logger.info(f"Workflow executed successfully: {entity_count} entities processed")

            return ExecuteResult(
                success=True,
                message=f"Successfully executed workflow with {entity_count} entities",
                target=output_identifier,
                dispatcher_key=request.dispatcher_key,
                target_type=target_type,
                entity_count=entity_count,
                validation_passed=is_satisfied,
                error_details=None,
                download_path=download_path,
                output_expectation_results=output_expectation_results,
            )

        except Exception as e:  # pylint: disable=broad-except
            logger.exception(f"Workflow execution failed: {e}")
            return ExecuteResult(
                success=False,
                message=f"Workflow execution failed: {str(e)}",
                target=request.target if target_type == "database" else "",
                dispatcher_key=request.dispatcher_key,
                target_type=target_type,
                entity_count=0,
                validation_passed=is_satisfied,
                error_details=str(e),
                download_path=None,
            )

    async def _validate_project(
        self,
        project: ShapeShiftProject,
        expectations_sidecar: ExpectationsSidecar,
    ) -> tuple[bool, list[str]]:
        """Run project validation.

        Args:
            project: Project to validate
            expectations_sidecar: Declarations loaded once for this run

        Returns:
            Tuple of (validation_passed, list_of_error_messages)
        """
        try:
            specification = CompositeProjectSpecification(project.cfg, expectations_sidecar=expectations_sidecar)
            is_valid: bool = specification.is_satisfied_by()

            if not is_valid:
                error_messages = []
                for error in specification.errors:
                    error_msg = str(error)
                    logger.error(f"Configuration error: {error_msg}")
                    error_messages.append(error_msg)
                return False, error_messages

            logger.info("Configuration validation passed successfully")
            return True, []

        except Exception as e:  # pylint: disable=broad-except
            logger.exception(f"Validation failed: {e}")
            return False, [f"Validation exception: {str(e)}"]

    def resolve_output_target(self, project_name: str, target: str, target_type: str) -> str:
        """Resolve a file or folder output beneath the project's managed output directory.

        Args:
            target: Server-managed output name or relative path
            target_type: Type of target (file, folder, database)

        Returns:
            Resolved absolute path
        """
        if target_type == "database":
            # Database targets are data source names, return as-is
            return target

        if not target or Path(target).is_absolute():
            raise ValueError("File and folder outputs must use a non-empty relative output name")

        project_root = resolve_contained_path(ProjectNameMapper.to_path(project_name), self.project_service.projects_dir)
        output_root = resolve_contained_path("outputs", project_root)
        target_path: Path = resolve_contained_path(target, output_root)

        if target_type == "folder":
            # Ensure parent directory exists for folder targets
            target_path.parent.mkdir(parents=True, exist_ok=True)
        elif target_type == "file":
            # Ensure parent directory exists for file targets
            target_path.parent.mkdir(parents=True, exist_ok=True)

        # Re-resolve after directory creation to detect a symlink swap during setup.
        target_path = resolve_contained_path(target, output_root)
        return str(target_path)

    def _output_identifier(self, project_name: str, target: str, target_type: str) -> str:
        """Convert an internal output path to the client-visible relative identifier."""
        if target_type == "database":
            return target

        output_root = (self.project_service.projects_dir / ProjectNameMapper.to_path(project_name) / "outputs").resolve()
        return str(Path(target).resolve().relative_to(output_root))

    def _build_download_path(self, project_name: str, target: str, target_type: str) -> str | None:
        """Create API download path for file-targeted dispatches."""
        if target_type != "file":
            return None

        encoded_target = quote(target, safe="")
        return f"/projects/{project_name}/execute/download?target={encoded_target}"

    def _add_timestamp_to_file_target(self, target: str, target_type: str) -> str:
        """Append a timestamp to file targets to avoid overwriting existing files."""
        if target_type != "file":
            return target

        path = Path(target)
        suffixes = "".join(path.suffixes)
        if suffixes:
            base_name = path.name[: -len(suffixes)]
        else:
            base_name = path.name

        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        new_name = f"{base_name}_{timestamp}{suffixes}"
        return str(path.with_name(new_name))


_execute_service: ExecuteService | None = None  # pylint: disable=invalid-name


def get_execute_service() -> ExecuteService:
    """Get singleton ExecuteService instance."""
    global _execute_service  # pylint: disable=global-statement
    if _execute_service is None:
        _execute_service = ExecuteService()
    return _execute_service
